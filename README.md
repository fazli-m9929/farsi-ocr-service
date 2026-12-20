# Farsi OCR Service

Extract Persian and English text from document images with FastAPI. Use the Persian web interface to inspect and edit a scan, or review a batch as it runs and download the successful results together. Both the Paddle and Ketab readers return text with four-corner polygons. Open a PDF in the single-image UI and choose a page to inspect its polygons, edit text and export that page. Use the batch UI to download text for the whole document. The batch endpoint processes PDF pages sequentially in document order and writes one TXT per input file, with form-feed page separators. Click a successful PDF in the batch UI to preview a page. Opening a PDF page renders it and runs OCR on demand. For PDF region coordinates, send a PDF to `POST /api/v1/ocr` or `/api/v1/ocr/preview` with the optional 1-based `page` form field (default 1). Single-image scans use their embedded resolution, while mixed and vector pages render at 300 DPI. Pages above 40 megapixels are rejected.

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
| [Batch UI](http://localhost:8000/ui/batch/) | Track each image, inspect recognized regions and download successful TXT files as a ZIP |
| [API documentation](http://localhost:8000/docs) | Try multipart requests with locally bundled Swagger UI 5.32.0, including offline |
| [Health endpoint](http://localhost:8000/api/v1/health) | Check readiness, active readers and queue depth |

## Using the web interface

Both pages have a Persian RTL layout and a theme button in the header. The initial theme follows your system preference. Choose **پوستهٔ تیره** or **پوستهٔ روشن** on either page to save the choice for both. FastAPI serves the interface, favicon and Vazirmatn font from `app/static/`.

### Inspect a single image

1. Open **/ui/** and drop an image or use the file picker. Choose **پیش‌فرض** for Paddle or **کتاب** for Ketab. Switching readers reruns OCR on the current image.
2. Leave **چرخش خودکار** enabled for automatic page orientation. Use the −90°, +90° or 180° controls to rerun OCR at a manual orientation. For a scan with a slight tilt, **نمای تراز** shows the deskewed layout used to determine reading order.
3. Select a polygon to highlight its text, or select a text row to locate it in the image. Pan, zoom, fit the page or hide polygons while reviewing the scan.
4. Edit or copy individual entries, copy all text, or export TXT or JSON. TXT follows the displayed reading order. JSON includes your edits and preserves the API’s region order and geometry.

### Review a batch and download the text

1. Open **/ui/batch/** or follow **پردازش دسته‌ای** from the single-image page. Select or drop your images, check the listed order, choose the reader and orientation, and click **پردازش**.
2. Watch the filenames as processing continues. A **✓** marks a successful image. A **✗** shows which image failed and why. Later images still run.
3. Click any successful filename to inspect its orientation-corrected image, even while later images are processing. Hover over a polygon or focus it with the keyboard to see its text. Click it or press Enter to copy. The preview reuses the OCR result and the locally selected image.
4. After processing finishes, click **دریافت ZIP** to download one UTF-8 TXT file per successful image. Entries retain their original positions: if the second image fails, the archive might contain `001-letter.txt` and `003-invoice.txt`. If every image fails, the page shows the errors and no download button appears.

For a quick batch export, select multiple images directly on **/ui/**. This shortcut downloads the ZIP automatically when successful results are available.

## HTTP API

All OCR endpoints accept multipart form data. Use `file` for a single image and repeat `files` for a batch.

| Method and path | Result |
| --- | --- |
| `POST /api/v1/ocr` | Document orientation and recognized regions as JSON |
| `POST /api/v1/ocr/preview` | OCR result plus the estimated tilt and reading order |
| `POST /api/v1/ocr/batch` | Combined TXT, a ZIP of successful results, or a per-image progress stream |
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

The service processes images sequentially in request order and continues after an individual failure. Choose the response format with the multipart field `output`.

| Output | Response |
| --- | --- |
| `txt` (default) | One UTF-8 document containing the successful pages in order, separated by form feeds. Save as `document.txt`. |
| `zip` | One numbered TXT file per successful image. Duplicate source names remain distinguishable by their original upload positions. |
| `progress` | A stream of newline-delimited JSON events, followed by a final archive event. |

Successful TXT and ZIP responses include the number of failed images in the `X-OCR-Failed` header. If every image fails, these formats return the first error with its upload position and filename.

For a progress client, read each JSON line as it arrives. Each image event contains its one-based `number` and an `error` field (null on success, otherwise a message). Send `include_regions=true` to include the single-image OCR `result` on successful events, as the batch preview does. The final event contains `archive`, a base64-encoded ZIP or null if all images failed.

## How recognition and reading order work

Both readers use Paddle for document orientation and text detection. Each detected quadrilateral is perspective-corrected into a crop. Paddle reads it with its recognition model. Ketab reads the same crop with line splitting disabled, so selecting Ketab retains Paddle’s polygons.

For TXT and preview layout, the service estimates a common tilt from the detected quadrilaterals and projects all four corners into that coordinate system. Gaps separate text blocks and columns. Vertical position groups fragments into rows, and the dominant script determines their direction. This helps with tilted scans, side-by-side columns and separate header fields. Overlapping regions and irregular tables can still require manual review. Blur, low resolution and handwriting can also reduce recognition accuracy.

## Worker pool and readiness

Each server process starts `THREAD_NUM` workers. Each worker loads its own Paddle orientation, detection and recognition models and its own Ketab reader before accepting jobs. Both readers use the same bounded queues for single images, previews and batch pages. With two workers, any mix of two OCR jobs can run concurrently. Starting additional server processes multiplies the number of model copies.

Poll `GET /api/v1/health` after startup. It returns HTTP 200 with `status: "ok"` and `ready: true` once **every worker has both readers ready**. During loading or after an initialization failure it returns HTTP 503. Each worker reports its reader states, `active_model` (null when idle), `queue_size` (waiting jobs) and `queue_capacity`. For a failed reader, check the server log, correct the model or runtime configuration and restart.

Single-image OCR returns HTTP 503 if the pool is unready or all worker queues are full. A busy, fully initialized pool still reports ready. Batch exports retain the per-image error behavior described above.

## Configuration and deployment

Edit `.env` in the project directory and restart the service after changing settings.

| Setting | Default | Purpose |
| --- | --- | --- |
| `DEVICE` | `cpu` | Select CPU, first GPU (`gpu`) or a CUDA device such as `gpu:1` |
| `THREAD_NUM` | `2` | Workers per process, each with both readers |
| `MAX_QUEUE_SIZE` | `32` | Waiting jobs per worker across both readers |
| `ORIENTATION_MODEL` | `PP-LCNet_x1_0_doc_ori` | Page orientation classifier |
| `DET_MODEL` | `PP-OCRv6_medium_det` | Text region detector |
| `REC_MODEL` | `arabic_PP-OCRv5_mobile_rec` | Paddle text reader |
| `KETAB_MODEL_DIR` | Unset | Local Ketab model directory. When unset, workers use the Hub loader at startup. |

### NVIDIA GPU

`DEVICE` applies to both readers. The default dependency set installs CPU runtimes. For GPU use, prepare a Python environment with compatible NVIDIA drivers, CUDA and cuDNN, using `paddlepaddle-gpu` and `onnxruntime-gpu` in place of their CPU packages. Set `DEVICE=gpu` or an indexed device in `.env`. Start with that environment’s `python -m main` so uv synchronization does not restore the CPU wheels. Ketab checks that its ONNX Runtime reader can activate the CUDA provider.

### Offline deployment

- Transfer the project and prepare its Python dependencies for the target OS, architecture and device.
- Copy the complete directories for the three configured Paddle models into the service user’s PaddleX cache, normally `~/.paddlex/official_models/`. The shared detector and orientation classifier are used with Ketab too.
- Copy the actual Ketab reader file to a path such as `/srv/ocr/ketab/models/v10.onnx`. If copying from a Hugging Face snapshot, dereference symlinks so the weights arrive on the offline host. Set `KETAB_MODEL_DIR=/srv/ocr/ketab` in `.env` to load the file directly.
- Start the service from the project directory and submit an image with each reader to verify the installation.

## License

The service is distributed under the [MIT License](LICENSE).
