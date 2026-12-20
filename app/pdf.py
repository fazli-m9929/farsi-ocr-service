"""Render one PDF page at a time. PDFium calls must be serialized."""
from contextlib import closing
from io import BytesIO
from math import ceil, hypot, isfinite
from threading import Lock

import pypdfium2 as pdfium

_pdf_lock = Lock()


def render_page(stream, number):
    try:
        with _pdf_lock, closing(pdfium.PdfDocument(stream)) as document:
            count = len(document)
            if not 1 <= number <= count:
                raise ValueError(f"PDF page must be between 1 and {count}")
            with closing(document[number - 1]) as page:
                width, height = page.get_size()
                scale = 300 / 72
                objects = page.get_objects(max_depth=1)
                image = next(objects, None)
                if isinstance(image, pdfium.PdfImage) and next(objects, None) is None:
                    matrix = image.get_matrix()
                    pixels_x, pixels_y = image.get_px_size()
                    x, y = hypot(matrix.a, matrix.b), hypot(matrix.c, matrix.d)
                    if x and y:
                        scale = max(pixels_x / x, pixels_y / y)
                if not all(isfinite(n) and n > 0 for n in (width, height, scale)):
                    raise ValueError("Invalid PDF page dimensions")
                if ceil(width * scale) * ceil(height * scale) > 40_000_000:
                    raise ValueError("PDF page exceeds the 40 megapixel rendering limit")
                with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
                    buffer = BytesIO()
                    bitmap.to_pil().save(buffer, format="PNG")
                    return buffer.getvalue(), count
    except pdfium.PdfiumError as exc:
        raise ValueError("Cannot read or render PDF page (invalid or encrypted PDF)") from exc
