"""A strip page 60 000 px tall opens whatever its width (Qt's own limit is 256 MB)."""
from PIL import Image
from PySide6.QtGui import QImageReader

import core.image_manager  # noqa: F401  sets the limit when imported


def test_a_page_over_256_mb_decoded_is_read(tmp_path):
    assert QImageReader.allocationLimit() >= 1024
    source = tmp_path / "tall.png"
    Image.new("L", (1200, 60000), 200).save(source, compress_level=1)
    reader = QImageReader(str(source))
    image = reader.read()
    assert not image.isNull(), reader.errorString()
    assert (image.width(), image.height()) == (1200, 60000)
