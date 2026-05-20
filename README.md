# pdfcutter

A desktop tool for extracting page ranges from PDF files. Built with Python + Tkinter, fully offline.

## Quick Start

Download `pdfcutter.exe` from [Releases](../../releases), double-click to run. No installation needed.

Or run from source:

```bash
pip install PyMuPDF Pillow
python pdfcutter.py
```

## How It Works

<table>
<tr><td width="70%">

1. **Open** a PDF → the first page appears in the viewer
2. **Browse** with scroll wheel, arrow keys, or Prev / Next buttons
3. **Select** pages in the right sidebar — single page or a range
4. **Preview** thumbnails, click any to enlarge
5. **Cut & Save** → a new PDF is created alongside the original

</td></tr>
</table>

### Output filename

`{original}_cut_{start}_{end}.pdf`

Always saved to the same folder as the source PDF.

## Features

**Page Navigation**
- Scroll wheel: continuous reading across pages — scroll past the bottom of one page to reach the next
- Keyboard: ← → arrow keys
- Toolbar: Prev / Next buttons + direct page number entry

**Page Selection**
- Single Page mode — extract one page
- Page Range mode — extract a contiguous block [start, end]
- 1-based numbering, closed interval
- Edge cases handled:
  - ≤ 0 → treated as page 1
  - > total pages → clamped to last page
  - start > end → error prompt
  - non-numeric input → error prompt

**Preview**
- After selecting a range, click **Preview Selected** to see a thumbnail grid
- Click any thumbnail to open a large preview popup (1000×1250)
- In the popup: navigate with ← → keys, scroll to zoom, Esc to close

**Fully Offline** — zero network calls, works anywhere.

## Building from source

```bash
# Create a clean environment (recommended, avoids bundling irrelevant packages)
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install PyMuPDF Pillow pyinstaller
pyinstaller --onefile --windowed --name pdfcutter pdfcutter.py
```

Output: `dist/pdfcutter.exe` (~35 MB).

## Dependencies

| Package | Purpose |
|---------|---------|
| [PyMuPDF](https://pymupdf.readthedocs.io/) | PDF rendering, page extraction |
| [Pillow](https://python-pillow.org/) | Image resizing |
| [Tkinter](https://docs.python.org/3/library/tkinter.html) | GUI (included with Python) |

## License

MIT
