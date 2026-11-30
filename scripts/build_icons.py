"""Build the platform icons from the project's existing SVG."""

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


root = Path(__file__).resolve().parents[1]
renderer = QSvgRenderer(str(root / 'static' / 'infinance-icon.svg'))
if not renderer.isValid():
    raise RuntimeError('Não foi possível ler o ícone SVG do INFinance.')

installer = root / 'installer'
image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
image.fill(0)
painter = QPainter(image)
painter.setRenderHint(QPainter.RenderHint.Antialiasing)
renderer.render(painter, QRectF(0, 0, image.width(), image.height()))
painter.end()
png = installer / 'infinance.png'
if not image.save(str(png)):
    raise RuntimeError('Falha ao gravar o ícone PNG.')

with Image.open(png) as icon:
    icon.save(installer / 'infinance.ico', sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    icon.save(installer / 'infinance.icns')
