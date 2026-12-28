"""Run the local application inside a native desktop window."""

import ctypes
import json
import os
import sys
from datetime import date
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QObject, QLockFile, QSettings, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QLineEdit, QMainWindow, QMessageBox, QSystemTrayIcon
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


class DesktopReminders(QObject):
    preference_changed = Signal()

    def __init__(self, page, window, data_dir):
        super().__init__(window)
        self.page = page
        self.settings_file = str(data_dir / 'desktop.ini')
        self.settings = self.open_settings()
        self.available = QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()
        self.tray = QSystemTrayIcon(window.windowIcon(), window)
        self.tray.setToolTip('INFinance')
        def focus_window():
            if window.isMinimized():
                window.showNormal()
            window.raise_()
            window.activateWindow()

        self.tray.messageClicked.connect(focus_window)
        self.timer = QTimer(window)
        self.timer.setInterval(60_000)
        self.timer.timeout.connect(self.poll)
        self.page.loadFinished.connect(lambda ok: self.poll() if ok else None)
        self.preference_changed.connect(self.apply_preference, Qt.ConnectionType.QueuedConnection)
        self.apply_preference()

    def open_settings(self):
        return QSettings(self.settings_file, QSettings.Format.IniFormat)

    def is_enabled(self):
        return self.available and self.open_settings().value('reminders/enabled', False, type=bool)

    def save_enabled(self, enabled):
        settings = self.open_settings()
        settings.setValue('reminders/enabled', enabled)
        settings.sync()
        if settings.status() != QSettings.Status.NoError:
            return False
        self.preference_changed.emit()
        return True

    @Slot()
    def apply_preference(self):
        enabled = self.is_enabled()
        self.tray.setVisible(enabled)
        if enabled:
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()

    def poll(self):
        if not self.timer.isActive():
            return
        world = QWebEngineScript.ScriptWorldId.ApplicationWorld.value
        self.page.runJavaScript(r'''
            (() => {
                globalThis.infinanceReminder = null;
                const route = document.querySelector('meta[name="infinance-desktop-reminder"]')?.content;
                if (!route || !/^\/(?:w\/[a-f0-9]{32}\/)?agenda\/lembrete$/.test(route)) return;
                fetch(route, {redirect: 'error', cache: 'no-store'})
                    .then(response => response.ok ? response.json() : null)
                    .then(value => { globalThis.infinanceReminder = value; })
                    .catch(() => {});
            })();
        ''', world)
        QTimer.singleShot(2500, lambda: self.page.runJavaScript(
            'JSON.stringify(globalThis.infinanceReminder ?? null)', world, self.notify,
        ))

    def notify(self, payload):
        if not self.timer.isActive() or not isinstance(payload, str) or not payload:
            return
        try:
            reminder = json.loads(payload)
        except ValueError:
            return
        if not isinstance(reminder, dict) or reminder.get('pending') is not True:
            return
        user, scope = reminder.get('user'), reminder.get('scope')
        if not isinstance(user, int) or user <= 0 or not isinstance(scope, str) or len(scope) != 32:
            return
        today = date.today().isoformat()
        if self.settings.value('reminders/day', '') != today:
            self.settings.setValue('reminders/day', today)
            self.settings.remove('reminders/notified')
        notified = self.settings.value('reminders/notified', [], type=list)
        key = f'{user}:{scope}'
        if key not in notified:
            self.settings.setValue('reminders/notified', [*notified, key])
            self.tray.showMessage('INFinance', 'Há vencimentos que precisam de atenção. Confira a agenda no aplicativo.')


def prompt_local_password_reset(app):
    from app import reset_password_for_local_user

    title = 'Redefinição local de senha'
    username, accepted = QInputDialog.getText(None, title, 'Nome de usuário')
    if not accepted:
        return 0
    password, accepted = QInputDialog.getText(None, title, 'Nova senha', QLineEdit.EchoMode.Password)
    if not accepted:
        return 0
    confirmation, accepted = QInputDialog.getText(None, title, 'Confirme a senha', QLineEdit.EchoMode.Password)
    if not accepted:
        return 0
    if confirmation != password:
        QMessageBox.warning(None, title, 'As senhas não conferem. Abra a redefinição novamente.')
        return 1
    try:
        with app.app_context():
            reset_password_for_local_user(username, password)
    except ValueError as error:
        QMessageBox.warning(None, title, str(error))
        return 1
    QMessageBox.information(None, title, 'Senha alterada. Entre novamente e gere um código em Minha conta.')
    return 0


def enable_smoke_test(view, origin, application):
    email = os.getenv('INFINANCE_SMOKE_EMAIL')
    password = os.getenv('INFINANCE_SMOKE_PASSWORD')
    if bool(email) != bool(password):
        raise ValueError('O teste de atualização exige o e-mail e a senha da conta de teste.')

    login = origin.resolved(QUrl('/login'))
    dashboard = origin.resolved(QUrl('/'))
    clients = origin.resolved(QUrl('/clients'))
    stage = login
    page = view.page()

    def after_login(valid):
        nonlocal stage
        if not valid:
            application.exit(2)
        elif email:
            stage = dashboard
            page.runJavaScript(
                f"""(() => {{
                    const form = document.querySelector('input[autocomplete=username]').form;
                    form.elements.username.value = {json.dumps(email)};
                    form.elements.password.value = {json.dumps(password)};
                    form.requestSubmit();
                }})()"""
            )
        else:
            application.exit(0)

    def after_dashboard(valid):
        nonlocal stage
        if not valid:
            application.exit(3)
        else:
            stage = clients
            view.setUrl(clients)

    def after_load(loaded):
        if not loaded or view.url() != stage:
            application.exit(2)
        elif stage == login:
            page.runJavaScript(
                """(() => {
                    const identity = document.querySelector('input[autocomplete=username]');
                    return Boolean(identity?.form?.elements.password);
                })()""", after_login,
            )
        elif stage == dashboard:
            page.runJavaScript("Boolean(document.querySelector('.dashboard-title'))", after_dashboard)
        else:
            page.runJavaScript(
                "document.querySelector('main').innerText.includes('Cliente Exemplo PF')",
                lambda valid: application.exit(0 if valid else 4),
            )

    view.loadFinished.connect(after_load)
    QTimer.singleShot(30_000, lambda: application.exit(2))
    view.setUrl(login)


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
    from app import DATA_DIR, app, email_reminder_worker

    lock = QLockFile(str(DATA_DIR / '.desktop.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if not smoke_test:
            QMessageBox.information(None, 'INFinance', 'O INFinance já está aberto para esta base de dados.')
        return 1

    if '--reset-local-password' in sys.argv:
        return prompt_local_password_reset(app)

    app.config.update(TRUSTED_HOSTS=['127.0.0.1'], ALLOW_LOCAL_SETUP=True, INFINANCE_DESKTOP=True)
    server = create_server(app, host='127.0.0.1', port=0, threads=4, clear_untrusted_proxy_headers=True)
    server_thread = Thread(target=server.run, name='INFinance HTTP', daemon=True)
    origin = QUrl(f'http://127.0.0.1:{server.effective_port}/')

    window = QMainWindow()
    window.setWindowTitle('INFinance')
    window.setWindowIcon(application.windowIcon())
    window.resize(1200, 800)
    window.setMinimumSize(320, 420)
    view = QWebEngineView(window)
    profile = QWebEngineProfile(application)
    page = LocalPage(profile, origin, view)
    page.newWindowRequested.connect(lambda request: page.open_external(request.requestedUrl()))
    profile.downloadRequested.connect(lambda download: save_download(download, window))
    view.setPage(page)
    window.setCentralWidget(view)
    reminders = DesktopReminders(page, window, DATA_DIR) if not smoke_test else None
    app.config['DESKTOP_REMINDERS'] = reminders
    server_thread.start()
    window.show()

    try:
        if smoke_test:
            enable_smoke_test(view, origin, application)
        else:
            view.setUrl(origin)
        with email_reminder_worker(enabled=not smoke_test):
            return application.exec()
    finally:
        if reminders is not None:
            reminders.timer.stop()
        server.task_dispatcher.shutdown()
        server.close()
        server_thread.join(timeout=2)
        lock.unlock()


if __name__ == '__main__':
    raise SystemExit(main())
