"""Run the local application inside a native desktop window."""

import ctypes
import os
import sys
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QLockFile, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox
from waitress import create_server


class LocalPage(QWebEnginePage):
    def __init__(self, profile, origin, parent):
        super().__init__(profile, parent)
        self.origin = origin

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if (url.scheme(), url.host(), url.port()) == ('http', '127.0.0.1', self.origin.port()):
            return True
        if navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            self.open_external(url)
        return False

    def open_external(self, url):
        if url.scheme() == 'https':
            QDesktopServices.openUrl(url)


def save_download(download, window):
    suggested = Path(download.downloadDirectory()) / download.suggestedFileName()
    target, _ = QFileDialog.getSaveFileName(window, 'Salvar exportação', str(suggested))
    if target:
        path = Path(target)
        download.setDownloadDirectory(str(path.parent))
        download.setDownloadFileName(path.name)
        download.accept()


def main():
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('INformigados.INFinance')
    application = QApplication([sys.argv[0]])
    application.setApplicationName('INFinance')
    application.setDesktopFileName('infinance')
    application.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / 'static' / 'infinance-icon.svg')))
    smoke_test = '--smoke-test' in sys.argv

    # The desktop server always uses an isolated local HTTP origin.
    os.environ['INFINANCE_SESSION_COOKIE_SECURE'] = '0'
    from app import DATA_DIR, SETUP_PASSWORD_FILE, app

    lock = QLockFile(str(DATA_DIR / '.desktop.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if not smoke_test:
            QMessageBox.information(None, 'INFinance', 'O INFinance já está aberto para esta base de dados.')
        return 1

    app.config.update(TRUSTED_HOSTS=['127.0.0.1'])
    server = create_server(app, host='127.0.0.1', port=0, threads=4, clear_untrusted_proxy_headers=True)
    server_thread = Thread(target=server.run, name='INFinance HTTP', daemon=True)
    server_thread.start()
    origin = QUrl(f'http://127.0.0.1:{server.effective_port}/')

    window = QMainWindow()
    window.setWindowTitle('INFinance')
    window.resize(1200, 800)
    window.setMinimumSize(320, 420)
    view = QWebEngineView(window)
    profile = QWebEngineProfile(application)
    page = LocalPage(profile, origin, view)
    page.newWindowRequested.connect(lambda request: page.open_external(request.requestedUrl()))
    profile.downloadRequested.connect(lambda download: save_download(download, window))
    view.setPage(page)
    window.setCentralWidget(view)
    window.show()

    if smoke_test:
        def check_login(loaded):
            if loaded:
                page.runJavaScript(
                    "document.querySelector('input[autocomplete=username]') !== null",
                    lambda valid: application.exit(0 if valid else 2),
                )
            else:
                application.exit(2)

        view.loadFinished.connect(check_login)
        QTimer.singleShot(30000, lambda: application.exit(2))
    elif SETUP_PASSWORD_FILE.exists():
        def show_setup_password():
            dialog = QMessageBox(window)
            dialog.setWindowTitle('Primeiro acesso ao INFinance')
            dialog.setText('Use a senha temporária para entrar e escolha uma nova senha.')
            dialog.setDetailedText(SETUP_PASSWORD_FILE.read_text(encoding='utf-8'))
            copy = dialog.addButton('Copiar senha', QMessageBox.ButtonRole.ActionRole)
            dialog.addButton('Fechar', QMessageBox.ButtonRole.RejectRole)
            dialog.exec()
            if dialog.clickedButton() is copy:
                password = dialog.detailedText().splitlines()[-1].split(': ', 1)[1]
                application.clipboard().setText(password)

        QTimer.singleShot(0, show_setup_password)

    view.setUrl(origin)
    try:
        return application.exec()
    finally:
        server.task_dispatcher.shutdown()
        server.close()
        server_thread.join(timeout=2)
        lock.unlock()


if __name__ == '__main__':
    raise SystemExit(main())
