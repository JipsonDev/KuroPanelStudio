# KuroPanel Studio

[![Release](https://img.shields.io/github/v/release/JipsonDev/KuroPanelStudio)](https://github.com/JipsonDev/KuroPanelStudio/releases/latest)
[![Tests](https://github.com/JipsonDev/KuroPanelStudio/actions/workflows/tests.yml/badge.svg)](https://github.com/JipsonDev/KuroPanelStudio/actions/workflows/tests.yml)
[![Downloads](https://img.shields.io/github/downloads/JipsonDev/KuroPanelStudio/total)](https://github.com/JipsonDev/KuroPanelStudio/releases)
![Windows x64](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)

[Español](README.md) · **English**

Desktop editor for OCR, translation, cleaning and typesetting of manhua, manhwa
and manga. Built with Python, PySide6, OpenCV and ONNX Runtime.

**Version 0.3.12** brings a dark interface with Text, Effects and Layers in view,
boxes that keep their layout when resized, and learning from your translation,
typesetting and cleaning corrections.

[Download the Windows x64 installer](https://github.com/JipsonDev/KuroPanelStudio/releases/download/v0.3.12/KuroPanelStudio-Setup-0.3.12-Windows-x64.exe)
· [Latest release](https://github.com/JipsonDev/KuroPanelStudio/releases/latest)
· [Changelog (Spanish)](CHANGELOG.md)

The installer bundles the local models and uses your graphics card (NVIDIA, AMD
or Intel with DirectX 12), or the CPU without one. You don't need to
install Python. API-based OCR and translation require credentials from the
provider you configure.

> [!WARNING]
> This project was developed mostly with AI assistance, under human direction
> and testing. It is experimental software and may have bugs affecting
> functionality, performance, compatibility or security, or cause loss of work.
> Keep copies of your original images and projects, always review the masks
> and check every export before using it in production.

KuroPanel Studio is an independent project. It is not affiliated with other
manga/manhua editors or with the supported model or API providers.

The application interface is available in **English** and Spanish: choose it in
**Settings → Interface**. The detailed technical notes in [`docs/`](docs/) are
written in Spanish.

## Screenshots

### Main interface

![Simplified KuroPanel Studio interface with synthetic pages](docs/images/editor-0.2.20.png)

The header holds file and export actions. The canvas keeps zoom, comparison and
navigation; **Selected box** groups text editing. Secondary settings stay
collapsed to leave more room for the chapter.

| Task | Where to find it |
| --- | --- |
| Open a folder, editable project or PSD/PSB | **Open**, in the header |
| Save the `.mseproj` project | **Save** or `Ctrl+S` |
| Detect boxes, run OCR, translate and clean | **Process** |
| Fix the text of a box | **Edit → Selected box** |
| Export a page, chapter or continuous strip | **Export**, in the header |
| Choose PNG, JPG, WEBP or PSD for pages | **Export → Page format** |
| Configure the logo and its placement | **App menu → Watermark** |

### Detection and OCR boxes

Numbered boxes keep the reading order and let you run OCR, translation,
cleaning and typesetting per region, page or chapter.

To detect a whole chapter:

1. Open the images and go to **Process → OCR**.
2. Under **Detect boxes · YOLO**, select **Whole chapter**.
3. Press **Detect chapter boxes** and review the regions found.

YOLO runs locally and needs no API key. The batch processes one page at a time,
shows progress and can be cancelled. Pages that already have boxes are kept to
protect OCR, translations and edits; to detect a page again, choose
**Current page**. Cancelling or failing applies no partial results, and
**Undo** reverts the whole batch.

For right-to-left manga, enable **Manga reading · right → left** under
**Process → OCR → Reading and clipboard**. It applies to the whole chapter,
renumbers existing boxes and is saved with the project.

![Detection boxes over speech balloons](docs/images/ocr-boxes.png)

### Non-destructive MI-GAN and LaMa cleaning

Several balloons before and after cleaning. The text mask and the cleaning
patches are stored separately from the original image.

MI-GAN is the default engine for new installs. You can choose MI-GAN or LaMa in
**Clean page → Cleaning engine → Local model**. Saved preferences are kept when
updating. Balloons with a uniform color still use protected filling around their
letters, without running a reconstruction network.

Large selections are cleaned in tiles at original resolution, with a spatial
limit per inference.

![Before and after LaMa cleaning](docs/images/lama-before-after.png)

### Typesetting and translation

![Translated text fitted inside a box](docs/images/typesetting.png)

### Retouch layers

![Original image, cleaning, paint and restore layers](docs/images/retouch-layers.png)

### Continuous strip

**Continuous strip** shows the chapter as a single strip you can edit in place.
The page in the center of the view is the regular canvas: OCR, boxes, text,
cleaning, brushes and watermarks work just like on a single page. Pages above
and below are shown with their text and cleaning; scroll to one, or click it,
and it becomes the editable page without losing your place. Pages remain
separate files in the project. **Export → Continuous strip as PNG…** saves
everything at original resolution, page by page, including text, retouching and
watermarks.

### Watermarks

The balanced preset for new configurations uses **22 % of the page width**,
**55 % opacity**, alternating sides, about **7,000 px between centers** and at
most **24 automatic marks per chapter**. In long chapters, the limit increases
the spacing to avoid clutter.

You can drag the marks on the canvas or in the strip; their positions are saved
per page and kept on export. **Use balanced preset** keeps the PNG and replaces
manual positions to redo the layout. Existing projects keep their settings
until you choose that preset.

The images shown are test material. Before reusing screenshots or pages in
public posts, make sure you have the necessary rights.

## Main features

- Local text detection with YOLO per page or chapter, including long pages.
- OCR per box, page or chapter through configurable providers.
- Translation with per-project glossaries and context.
- Cleaning with OCR mask and MI-GAN or LaMa ONNX, with CPU fallback or CUDA acceleration.
- Mask preview and manual correction of false positives.
- Paint, mask and restore-original brushes.
- Non-destructive layers with independent visibility, opacity and lock.
- Typesetting with font profiles, styles, stroke, gradient and glow.
- SFX tools with perspective, curves and warping.
- Western or right-to-left manga reading order.
- Import PNG, JPEG, WebP, PSD and PSB.
- Persistent `.mseproj` projects, autosave and incremental backups.
- Editable continuous strip: OCR, boxes, text and cleaning without leaving the strip.
- Movable watermarks and continuous placement with a per-chapter limit.
- Export per page, chapter or single strip as PNG at original resolution.
- Before/after comparison with a draggable divider.
- RAM, VRAM and processing time monitor.
- Spanish or English interface, selectable in **Settings → Interface**.

## Requirements

- Windows 10 or 11, 64-bit.
- Python 3.11 or later to run from source. The current development version is
  tested with Python 3.14.
- 8 GB of RAM minimum; 16 GB or more recommended for long strips.
- About 4 GB of free space for environment, models and caches.
- Optional DirectX 12 graphics card: cleaning and detection are much faster.
- Git LFS to download the models stored in the repository.

## Installing on Windows with the `.exe` installer (recommended)

If you only want to use KuroPanel Studio, you don't need Python, Git or the
source code:

1. Open the [Releases](https://github.com/JipsonDev/KuroPanelStudio/releases) page.
2. In the latest version, download
   `KuroPanelStudio-Setup-<version>-Windows-x64.exe`.
3. Run the installer and, if you like, enable the desktop shortcut.
4. Open **KuroPanel Studio** from the Start menu or the shortcut.

The installed app checks for updates on startup (you can turn this off in
**Settings → Interface**) and lets you check manually from the top menu. When a
new version is available on GitHub Releases, it downloads the installer,
verifies its SHA-256 and applies it when you close the current session.

The installer works on Windows x64, installs in the user folder and needs no
administrator rights. It includes the app, the models and the runtime
dependencies. API credentials are not included: each user sets their own inside
the program.

Windows may show a SmartScreen warning because this version is not yet
digitally signed. Verify the download by comparing its SHA-256 with the
`SHA256SUMS.txt` file in the same Release.

## Installing from source

Install Git LFS before cloning, because the ONNX models don't fit in the normal
Git flow:

```powershell
git lfs install
git clone https://github.com/JipsonDev/KuroPanelStudio.git
cd KuroPanelStudio
git lfs pull

py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

For NVIDIA, use a clean environment and install the GPU variant:

```powershell
py -3.14 -m venv .venv-gpu
.\.venv-gpu\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-gpu.txt
python main.py
```

CUDA support depends on compatible versions of ONNX Runtime, CUDA and cuDNN. If
CUDA initialization fails, select CPU or Automatic in Settings.

## Models

The `Models/` folder must contain:

- `migan_pipeline_v2.onnx`: MI-GAN reconstruction engine, default for new installs.
- `lama.onnx`: reconstruction of masked areas.
- `ocr.onnx`: local text mask generation for cleaning.
- `yolo12s_animetext.onnx`: text region detector.
- `yolo12s_1class.yaml`: detector metadata.
- `yolo12s_animetext.pt`: optional fallback for development.

`*.onnx`, `*.pt` and `*.safetensors` files are tracked with Git LFS in
`.gitattributes`.

## Recommended workflow

1. Open an image folder, an editable project or a PSD/PSB.
2. In **Process → OCR**, detect boxes with YOLO on the page or the whole chapter.
3. Configure the OCR **Provider and model** and recognize pending text.
4. In **Process → Clean**, prepare the mask, fix false positives and apply
   cleaning with MI-GAN or LaMa. Chapter cleaning is automatic.
5. Translate using the project glossary and review the text of each box.
6. Apply typography profiles and adjust watermarks if needed.
7. Save the project, compare original/result and choose the scope in **Export**.

## Credentials and privacy

Keys for Alibaba, Gemini, DeepSeek and other providers are entered in Settings.
On Windows they are stored encrypted for the current user with DPAPI.
`api_configs.json`, `credentials.dat`, virtual environments, builds and
temporary data must never be published.

The app may send crops of the boxes to the APIs chosen by the user. Review each
provider's privacy policy before processing confidential content.

## Projects, layers and export

- `.mseproj` files store boxes, OCR, translations, styles and patches.
- The original image is kept as a read-only base.
- MI-GAN/LaMa cleaning, paint and restore are stored as independent patches.
- `Ctrl+S` saves; `Ctrl+Z` undoes; `Ctrl+Y` or `Ctrl+Shift+Z` redoes.
- Exports don't include boxes, numbers or canvas controls.

## Tests

```powershell
pip install pytest
python -m pytest -q
```

The **Tests** workflow runs the suite on every push to `main` and on every pull
request. Automated tests reduce regressions, but they don't guarantee that
every page, font, GPU, language or balloon style works correctly. Report
failures including OS, hardware, steps and a sample you can legally share.

## Building for Windows

```powershell
.\build_windows.ps1 -Version 0.3.12          # installable app
.\build_windows_compact.ps1                  # compact CPU-first edition
.\build_installer.ps1 -Version 0.3.12        # x64 installer with Inno Setup 6
```

The GitHub installer is generated in `github-release/KuroPanelStudio-v0.3.12/`.
Use `-LocalOnly` in both commands to build a local installer in
`local-builds/KuroPanelStudio-v0.3.12/`. On GitHub, pushing a `vX.Y.Z` tag
starts the Windows workflow that tests, builds and attaches the installer and
release notes to the Release.

## Project structure

```text
core/        OCR, detection, cleaning, project and performance logic
ui/          windows, panels, canvas and tools
scripts/     Photoshop integration and test utilities
tests/       automated tests
Models/      local models managed with Git LFS
assets/      icons, styles and Windows metadata
docs/images/ screenshots used in this README
installer/   reproducible Inno Setup configuration
```

## Contributing

Bug reports and improvements are welcome, but carefully review any code
generated or modified with AI. A contribution should explain what it changes,
how it was tested and which known risks remain. Don't include API keys,
third-party copyrighted material or personal files.

See the [contributing guide](CONTRIBUTING.md) (Spanish, English PRs welcome)
and report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

The code license has not been chosen yet. Until a `LICENSE` file exists, the
code keeps the default copyright and no permission is granted to redistribute
or modify it. Bundled models keep their own licenses, included in `Models/`.
