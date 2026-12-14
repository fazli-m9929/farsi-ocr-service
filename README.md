# Farsi OCR Service

A Persian (Farsi) and English OCR service built with PaddleOCR and FastAPI.

This project provides an end-to-end OCR pipeline for extracting text
from images and documents, with support for text detection, orientation
handling, perspective correction, and text recognition.

## Overview

The goal of this project is to provide a practical OCR API for Persian
documents, where common OCR challenges include:

- Low-quality scans
- Blurry or distorted images
- Different Persian fonts
- Connected Arabic-script characters
- Mixed Persian and English content
- Rotated and perspective-distorted text

## OCR Pipeline

    Input Image
         |
         v
    Document Orientation Detection
         |
         v
    Image Rotation Correction
         |
         v
    Text Detection
         |
         v
    Text Polygon Extraction
         |
         v
    Perspective Transformation
         |
         v
    Text Recognition
         |
         v
    JSON Response

## Features

- Persian (Farsi) OCR
- English OCR support
- Text bounding box detection
- Polygon-based text extraction
- Perspective correction for rotated text regions
- Document orientation handling
- REST API interface
- Editable OCR results and interactive polygon overlays in a Persian RTL interface

## Technologies

- Python
- FastAPI
- PaddleOCR
- OpenCV
- NumPy
- UV package manager

## Models

Current OCR pipeline uses:

### Text Detection

    PP-OCRv6_medium_det

Used for locating text regions and generating text polygons.

### Text Recognition

    arabic_PP-OCRv5_mobile_rec

Used for Persian/Arabic script recognition.

The recognition model can be replaced with a custom fine-tuned model for
domain-specific documents.

## Installation

Clone the repository:

``` bash
git clone https://github.com/fazli-m9929/farsi-ocr-service.git
cd farsi-ocr-service
```

Install dependencies:

``` bash
uv sync
```

## Running the Service

Start the API:

``` bash
uv run python -m main
```

The API will be available at:

    http://localhost:8000

## API Usage

### OCR Endpoint

    POST /api/v1/ocr

Example request:

``` bash
curl -X POST \
  -F "file=@example.png" \
  http://localhost:8000/api/v1/ocr
```

Example response:

``` json
{
     "orientation": "90",
     "data": [
          {
               "index": 0,
               "poly": [[370.0, 568.0], [442.0, 568.0], [442.0, 579.0], [370.0, 579.0]],
               "orientation": "0",
               "text": "نمونه متن فارسی"
          },
          {
               "index": 1,
               "poly": [[787.0, 568.0], [832.0, 566.0], [833.0, 580.0], [788.0, 582.0]],
               "orientation": "0",
               "text": "نمونه متن"
          }
     ]
}
```

## Project Structure

    farsi-ocr-service/
    |
    ├── app/
    │   ├── main.py
    │   ├── routes.py
    │   ├── worker.py
    │   ├── models.py
    │   ├── config.py
    │   ├── utils.py
    │   └── static/
    |
    ├── main.py
    |
    ├── pyproject.toml
    └── README.md

## Limitations

OCR accuracy depends heavily on the input image quality.

Current limitations:

- Very low-resolution images
- Severe blur
- Highly damaged documents
- Complex handwriting
- Unusual fonts

Better results can be achieved by fine-tuning the recognition model on
domain-specific Persian datasets.

## Future Improvements

- Docker deployment
- Batch OCR processing
- Persian-specific fine-tuned recognition model
- Document layout analysis
- Table extraction
- Improved confidence-based recognition retries
- Automated model management

## License

MIT License

## Persian web interface

Start the service with `uv run python main.py` and open <http://localhost:8000/ui/>.
Drop an image onto the upload area or choose a file to run OCR. Select a region
to edit its text, drag the image background to pan, and use the zoom or fit
controls to adjust the preview. TXT follows the displayed reading order.
JSON preserves the API ordering and geometry and includes your text edits.

The preview applies document orientation before drawing polygons. Use the
90-degree rotation button to turn the image and overlays together. You can
toggle overlays and switch themes. The browser remembers your theme choice.
FastAPI serves the interface and its bundled Vazirmatn font from `app/static/`.
The font includes its [SIL Open Font License](app/static/fonts/OFL.txt).

Interactive API documentation is available at <http://localhost:8000/docs>.
Use `GET /api/v1/health` to check service and worker status.

### Select the OCR engine

In the UI, switch between پیش‌فرض (Paddle) and کتاب (Ketab) to process the current image.
For API requests, send the multipart fields `file` and `model` to `POST /ocr`
or `POST /api/v1/ocr`. Omitting `model` selects Paddle. Both engines return the
same schema. Both engines apply Paddle document orientation correction before line detection.
Both readers use the same Paddle quadrilaterals and perspective-corrected crops. Ketab reads each rectified crop once.

```bash
curl -F 'file=@sample.png' -F 'model=paddle' http://localhost:8000/ocr
curl -F 'file=@sample.png' -F 'model=ketab' http://localhost:8000/ocr
```

### CPU and NVIDIA GPU

Set `DEVICE=cpu`, `DEVICE=gpu` (first GPU), or `DEVICE=gpu:1` (second GPU) in
`.env`, then restart the service. This setting applies to both engines.
The default installation uses CPU runtimes. For a GPU deployment, prepare an
environment with compatible NVIDIA drivers, CUDA and cuDNN, replacing
`paddlepaddle` with `paddlepaddle-gpu` and `onnxruntime` with
`onnxruntime-gpu`. Start that environment with its Python executable so
synchronization with the CPU dependency set does not reinstall the CPU wheels.
Ketab checks CUDA provider activation for its reader.

### Load Ketab offline

Set `KETAB_MODEL_DIR` in the service's .env to an absolute directory containing
`models/v10.onnx`. Copy the actual file contents if
your source snapshot uses symbolic links. Restart the service. With this
setting Ketab opens the reader file directly and skips Hugging Face lookups.
Paddle still needs its configured detection, orientation and recognition
model directories in the service user's PaddleX cache.

The optional multipart field `orientation` defaults to `auto` for both readers. Use `0` to skip document rotation or `90`, `180`, or `270` to apply that many degrees counterclockwise to the uploaded image before detection. Rotating the preview reruns OCR with the selected angle.
