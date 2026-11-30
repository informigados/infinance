# Componentes da distribuição desktop

O código do INFinance está sob a licença MIT em `LICENSE`. O aplicativo usa PySide6/Qt e Qt WebEngine como bibliotecas dinâmicas separadas. Os avisos e as licenças dos pacotes Qt ficam em `licenses/` na distribuição. Qt WebEngine também inclui componentes Chromium com licenças próprias.

- [Código-fonte do Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/)
- [Código-fonte do Qt](https://download.qt.io/official_releases/qt/)
- [Código-fonte do Qt WebEngine](https://code.qt.io/cgit/qt/qtwebengine.git/)
- [Avisos de terceiros do Qt WebEngine](https://doc.qt.io/qt-6/qtwebengine-3rdparty.html)

Para substituir as bibliotecas por uma compilação compatível, use o código-fonte do INFinance, instale as bibliotecas Qt correspondentes no ambiente de build e execute novamente os passos de empacotamento do README. O programa não impede a modificação das bibliotecas para depuração. A distribuição também inclui Python, Flask, Waitress, openpyxl, ReportLab e a fonte DejaVu.
