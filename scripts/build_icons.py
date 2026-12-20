"""Extract the INFinance symbol and build the platform icons."""

from pathlib import Path
from xml.etree import ElementTree

from PIL import Image
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


root = Path(__file__).resolve().parents[1]
svg_namespace = 'http://www.w3.org/2000/svg'
ElementTree.register_namespace('', svg_namespace)
logo = ElementTree.parse(root / 'static' / 'infinance-logo.svg')
mark = logo.find(f".//{{{svg_namespace}}}g[@id='brand-mark']")
if mark is None:
    raise RuntimeError('O símbolo da marca não foi encontrado na logo.')

icon = ElementTree.Element(
    f'{{{svg_namespace}}}svg',
    {'viewBox': '0 0 64 64', 'role': 'img', 'aria-label': 'INFinance'},
)
icon.append(mark)
ElementTree.indent(icon, space='  ')
icon_svg = ElementTree.tostring(icon, encoding='utf-8') + b'\n'
icon_path = root / 'static' / 'infinance-icon.svg'
if not icon_path.exists() or icon_path.read_bytes() != icon_svg:
    icon_path.write_bytes(icon_svg)

renderer = QSvgRenderer(str(icon_path))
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
    wizard_icon = icon.resize((55, 55), Image.Resampling.LANCZOS)
    wizard_background = Image.new('RGB', wizard_icon.size, 'white')
    wizard_background.paste(wizard_icon, mask=wizard_icon.getchannel('A'))
    wizard_background.save(installer / 'infinance-wizard.bmp')
