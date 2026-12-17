import pytesseract
import fitz
import os
import sys

from pathlib import Path
from PIL import Image
from io import BytesIO


# Locate the application folder
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).parent
else:
    BASE_DIR = Path(__file__).resolve().parent


# Configure bundled Tesseract OCR
TESSERACT_DIR = BASE_DIR / "tesseract"
TESSERACT_EXE = TESSERACT_DIR / "tesseract.exe"
TESSDATA_DIR = TESSERACT_DIR / "tessdata"

pytesseract.pytesseract.tesseract_cmd = str(TESSERACT_EXE)
os.environ["TESSDATA_PREFIX"] = str(TESSDATA_DIR)


def extract_receipt_text(file_path):
    """Extract raw text from a receipt image or PDF."""

    # Handle PDF files
    if file_path.lower().endswith(".pdf"):
        pdf_document = fitz.open(file_path)
        extracted_text = []

        for page in pdf_document:
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
            image_bytes = pix.tobytes("png")
            image = Image.open(BytesIO(image_bytes))

            text = pytesseract.image_to_string(
                image,
                config="--psm 6"
            )

            extracted_text.append(text)

        pdf_document.close()
        return "\n".join(extracted_text)

    # Handle JPG, JPEG and PNG images
    image = Image.open(file_path)

    text = pytesseract.image_to_string(
        image,
        config="--psm 6"
    )

    return text
