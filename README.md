# Farsi OCR Service

Extract Persian and English text from document images with FastAPI. Use the Persian web interface to inspect and edit a scan, or upload a batch and download one text file per image. Both the Paddle and Ketab readers return text with four-corner polygons. For a PDF, render each page to an image before uploading.

## Quick start

Use Python 3.12 and uv. From a fresh checkout, run the following commands.

```bash
git clone https://github.com/fazli-m9929/farsi-ocr-service.git
cd farsi-ocr-service
uv sync
cp .env.example .env
uv run python -m main
```

The default configuration runs on CPU and listens on port 8000. Allow network access for initial model downloads, or prepare the model files as described under **Offline deployment**.

| Open locally | Purpose |
| --- | --- |
| [Single-image UI](http://localhost:8000/ui/) | Inspect polygons, compare readers, edit text and export results |
| [Batch UI](http://localhost:8000/ui/batch/) | Process several images and download a ZIP of TXT files |
| [API documentation](http://localhost:8000/docs) | Try multipart requests interactively |
| [Health endpoint](http://localhost:8000/api/v1/health) | Check service and worker status |

## Using the web interface

### Inspect a single image

1. Open **/ui/** and drop an image or use the file picker. Choose **پیش‌فرض** for Paddle or **کتاب** for Ketab. Switching readers reruns OCR on the current image.
2. Leave **چرخش خودکار** enabled for automatic page orientation. Use the −90°, +90° or 180° controls to rerun OCR at a manual orientation. For a scan with a slight tilt, **نمای تراز** shows the deskewed layout used to determine reading order.
3. Select a polygon to highlight its text, or select a text row to locate it in the image. Pan, zoom, fit the page or hide polygons while reviewing the scan.
4. Edit or copy individual entries, copy all text, or export TXT or JSON. TXT follows the displayed reading order. JSON includes your edits and preserves the API’s region order and geometry.

FastAPI serves the RTL interface, favicon and Vazirmatn font from `app/static/`. The browser remembers the selected light or dark theme.

### Download text for multiple images

Follow **پردازش دسته‌ای** from the main page or open **/ui/batch/**. Select or drop the images, review their listed order, choose the reader and orientation, and click **پردازش و دریافت ZIP**. Each image produces a separate UTF-8 file, such as `001-letter.txt` and `002-invoice.txt`. The numeric prefix preserves upload order and distinguishes images with the same name. Selecting several images directly on the main page also downloads a ZIP.

## HTTP API

All OCR endpoints accept multipart form data. Use `file` for a single image and repeat `files` for a batch.

| Method and path | Result |
| --- | --- |
| `POST /api/v1/ocr` or `POST /ocr` | Document orientation and recognized regions as JSON |
| `POST /api/v1/ocr/ketab` | Same JSON format using the Ketab reader |
| `POST /api/v1/ocr/preview` | OCR result plus the estimated tilt and reading order |
| `POST /api/v1/ocr/batch` | Combined TXT by default, or a ZIP with one TXT per image |
| `GET /api/v1/health` | Service and worker status |

### Single image

```bash
curl --fail -F 'file=@scan.png' -F 'model=ketab' -F 'orientation=auto' \
  http://localhost:8000/api/v1/ocr
```

The shared OCR, preview and batch routes accept `model=paddle` (default) or `model=ketab`. Both readers accept `orientation=auto` (default), `0` to keep the uploaded orientation, or `90`, `180` or `270` to apply a counterclockwise rotation before detection.

```json
{
  "orientation": "90",
  "data": [
    {
      "index": 0,
      "poly": [[370, 568], [442, 568], [442, 579], [370, 579]],
      "orientation": "0",
      "text": "نمونه متن فارسی"
    }
  ]
}
```

Polygon coordinates are pixels in the **orientation-corrected image**. Apply the returned document rotation before drawing overlays, then scale the image and polygons together. For reading order, the preview route wraps this response in `result` and adds `tilt` in degrees and `blocks`, a list of blocks containing rows of region indices.

### Batch export

```bash
curl --fail -F 'files=@letter.png' -F 'files=@invoice.jpg' \
  -F 'model=ketab' -F 'output=zip' \
  http://localhost:8000/api/v1/ocr/batch -o pages.zip
```

For a single document assembled from several page images, omit `output=zip` or send `output=txt` and save the response as `document.txt`. Pages are processed sequentially in request order and separated by form feeds in combined TXT. A rejected image fails the batch, and the error identifies its position and filename.

## How recognition and reading order work

Both readers use Paddle for document orientation and text detection. Each detected quadrilateral is perspective-corrected into a crop. Paddle reads it with its recognition model. Ketab reads the same crop with line splitting disabled, so selecting Ketab retains Paddle’s polygons.

For TXT and preview layout, the service estimates a common tilt from the detected quadrilaterals and projects all four corners into that coordinate system. Gaps separate text blocks and columns. Vertical position groups fragments into rows, and the dominant script determines their direction. This helps with tilted scans, side-by-side columns and separate header fields. Overlapping regions and irregular tables can still require manual review. Blur, low resolution and handwriting can also reduce recognition accuracy.

## Configuration and deployment

Edit `.env` in the project directory and restart the service after changing settings.

| Setting | Default | Purpose |
| --- | --- | --- |
| `DEVICE` | `cpu` | Select CPU, first GPU (`gpu`) or a CUDA device such as `gpu:1` |
| `THREAD_NUM` | `2` | Paddle worker count |
| `MAX_QUEUE_SIZE` | `32` | Paddle queue capacity |
| `ORIENTATION_MODEL` | `PP-LCNet_x1_0_doc_ori` | Page orientation classifier |
| `DET_MODEL` | `PP-OCRv6_medium_det` | Text region detector |
| `REC_MODEL` | `arabic_PP-OCRv5_mobile_rec` | Paddle text reader |
| `KETAB_MODEL_DIR` | Unset | Local Ketab model directory. When unset, Ketab loads its reader from the Hub. |

### NVIDIA GPU

`DEVICE` applies to both readers. The default dependency set installs CPU runtimes. For GPU use, prepare a Python environment with compatible NVIDIA drivers, CUDA and cuDNN, using `paddlepaddle-gpu` and `onnxruntime-gpu` in place of their CPU packages. Set `DEVICE=gpu` or an indexed device in `.env`. Start with that environment’s `python -m main` so uv synchronization does not restore the CPU wheels. Ketab checks that its ONNX Runtime reader can activate the CUDA provider.

### Offline deployment

- Transfer the project and prepare its Python dependencies for the target OS, architecture and device.
- Copy the complete directories for the three configured Paddle models into the service user’s PaddleX cache, normally `~/.paddlex/official_models/`. The shared detector and orientation classifier are used with Ketab too.
- Copy the actual Ketab reader file to a path such as `/srv/ocr/ketab/models/v10.onnx`. If copying from a Hugging Face snapshot, dereference symlinks so the weights arrive on the offline host. Set `KETAB_MODEL_DIR=/srv/ocr/ketab` in `.env` to load the file directly.
- Start the service from the project directory and submit an image with each reader to verify the installation.

## License

The service is distributed under the [MIT License](LICENSE).
