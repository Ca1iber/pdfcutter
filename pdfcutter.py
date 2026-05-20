"""
pdfcutter — PDF cropping tool with Tkinter GUI.
Open a PDF, select a page range, preview thumbnails, save the cut range.
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

import fitz
from PIL import Image, ImageTk


# ---------------------------------------------------------------------------
# PdfDocument — thin wrapper around fitz.Document
# ---------------------------------------------------------------------------

class PdfDocument:
    def __init__(self, filepath: str) -> None:
        self.filepath = filepath
        self._doc = fitz.open(filepath)

    def close(self) -> None:
        if self._doc is not None:
            self._doc.close()
            self._doc = None

    @property
    def page_count(self) -> int:
        return self._doc.page_count if self._doc is not None else 0

    @property
    def is_open(self) -> bool:
        return self._doc is not None

    def render_page(self, page_num: int, zoom: float = 1.0) -> Image.Image:
        """Render *page_num* (0-based) to a PIL Image at the given zoom factor."""
        page = self._doc[page_num]
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        mode = "RGB" if pix.n == 3 else ("RGBA" if pix.n == 4 else "L")
        return Image.frombytes(mode, (pix.width, pix.height), pix.samples)

    def save_selection(self, start: int, end: int, output_path: str) -> str:
        """Extract pages [start, end] (0-based, inclusive) and save to *output_path*."""
        new_doc = fitz.open()
        new_doc.insert_pdf(self._doc, from_page=start, to_page=end)
        new_doc.save(output_path)
        new_doc.close()
        return output_path


# ---------------------------------------------------------------------------
# ScrollableThumbnailGrid — preview grid in a scrollable canvas
# ---------------------------------------------------------------------------

class ScrollableThumbnailGrid(tk.Frame):
    THUMB_TARGET_WIDTH = 150
    PADDING = 8
    MAX_COLS = 3

    def __init__(self, parent: tk.Widget, **kwargs: object) -> None:
        super().__init__(parent, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0, bg="#f0f0f0")
        self.scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.inner_frame = ttk.Frame(self.canvas)
        self.inner_frame_id = self.canvas.create_window((0, 0), window=self.inner_frame, anchor=tk.NW)

        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.inner_frame.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self._bind_mousewheel()

        self._photo_images: list[ImageTk.PhotoImage] = []
        self._cols = self.MAX_COLS

    def _bind_mousewheel(self) -> None:
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<MouseWheel>", self._on_mousewheel)

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_frame_configure(self, event: tk.Event) -> None:  # noqa: ARG002
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self._cols = max(1, min(self.MAX_COLS, event.width // (self.THUMB_TARGET_WIDTH + self.PADDING * 2)))
        self.inner_frame.configure(width=event.width)

    def clear(self) -> None:
        for child in self.inner_frame.winfo_children():
            child.destroy()
        self._photo_images.clear()
        self.canvas.yview_moveto(0)

    def populate(self, images: list[Image.Image], on_click: object = None) -> None:
        self.clear()
        cols = self._cols
        for i, pil_img in enumerate(images):
            # Resize to target width while preserving aspect ratio
            w, h = pil_img.size
            ratio = self.THUMB_TARGET_WIDTH / w
            new_size = (self.THUMB_TARGET_WIDTH, int(h * ratio))
            pil_resized = pil_img.resize(new_size, Image.LANCZOS)
            photo = ImageTk.PhotoImage(pil_resized)
            self._photo_images.append(photo)

            row, col = divmod(i, cols)
            # Use a Label to display the thumbnail — bind click for large preview
            lbl = tk.Label(self.inner_frame, image=photo, cursor="hand2" if on_click else "",
                           bg="#f0f0f0")
            lbl.grid(row=row, column=col, padx=self.PADDING, pady=(self.PADDING, 1))
            if on_click is not None:
                lbl.bind("<Button-1>", lambda e, idx=i: on_click(idx))

            page_lbl = ttk.Label(self.inner_frame, text=f"p.{i + 1}", anchor=tk.CENTER)
            page_lbl.grid(row=row, column=col, padx=self.PADDING, pady=(0, self.PADDING))


# ---------------------------------------------------------------------------
# PdfCutterApp — main application
# ---------------------------------------------------------------------------

class PdfCutterApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("PDF Cutter")
        self.root.minsize(1100, 900)
        self.root.geometry("1500x1380")

        self.pdf_doc: Optional[PdfDocument] = None
        self.current_page: int = 0         # 0-based
        self.page_count: int = 0
        self.selection_start: int = 1      # 1-based
        self.selection_end: int = 1        # 1-based
        self.selection_mode: str = "single"
        self.preview_images: list[Image.Image] = []
        self.has_valid_preview: bool = False
        self._popup_photo: Optional[ImageTk.PhotoImage] = None

        self._setup_variables()
        self._build_menu()
        self._build_toolbar()
        self._build_main_area()
        self._build_status_bar()
        self._bind_accelerators()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Variable setup
    # ------------------------------------------------------------------

    def _setup_variables(self) -> None:
        self.var_sel_mode = tk.StringVar(value="single")
        self.var_single_page = tk.StringVar(value="")
        self.var_range_start = tk.StringVar(value="")
        self.var_range_end = tk.StringVar(value="")
        self.var_page_entry = tk.StringVar(value="")
        self.var_page_total = tk.StringVar(value="of 0")
        self.var_status = tk.StringVar(value="Ready")

    # ------------------------------------------------------------------
    # Menu
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open...", accelerator="Ctrl+O", command=self.open_pdf)
        file_menu.add_command(label="Close", accelerator="Ctrl+W", command=self.close_pdf)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", accelerator="Ctrl+Q", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)
        self.root.config(menu=menubar)

    # ------------------------------------------------------------------
    # Toolbar
    # ------------------------------------------------------------------

    def _build_toolbar(self) -> None:
        toolbar = ttk.Frame(self.root, padding=(5, 3))
        toolbar.pack(side=tk.TOP, fill=tk.X)

        self.btn_open = ttk.Button(toolbar, text="Open PDF", command=self.open_pdf)
        self.btn_open.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Separator(toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=4)

        self.btn_prev = ttk.Button(toolbar, text="◀ Prev", command=self.go_prev)
        self.btn_prev.pack(side=tk.LEFT, padx=2)

        ttk.Label(toolbar, text=" Page ").pack(side=tk.LEFT)
        self.entry_page = ttk.Entry(toolbar, textvariable=self.var_page_entry, width=5, justify=tk.CENTER)
        self.entry_page.pack(side=tk.LEFT)
        self.entry_page.bind("<Return>", self._on_page_entry)

        self.lbl_total = ttk.Label(toolbar, textvariable=self.var_page_total)
        self.lbl_total.pack(side=tk.LEFT)

        self.btn_next = ttk.Button(toolbar, text="Next ▶", command=self.go_next)
        self.btn_next.pack(side=tk.LEFT, padx=2)

        self._update_nav_state()

    # ------------------------------------------------------------------
    # Main area: PanedWindow (viewer + controls)
    # ------------------------------------------------------------------

    def _build_main_area(self) -> None:
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=3)
        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(0, weight=1)

        # --- Viewer (left, takes all remaining space) ---
        viewer_frame = ttk.Frame(main_frame)
        viewer_frame.grid(row=0, column=0, sticky="nsew")
        self._build_viewer(viewer_frame)

        # --- Sidebar (right, fixed width) ---
        sidebar = ttk.Frame(main_frame, width=340)
        sidebar.grid(row=0, column=1, sticky="ns", padx=(5, 0))
        sidebar.grid_propagate(False)
        self._build_selection_panel(sidebar)
        self._build_preview_panel(sidebar)

    # ------------------------------------------------------------------
    # Viewer — scrollable canvas for single-page display
    # ------------------------------------------------------------------

    def _build_viewer(self, parent: ttk.Frame) -> None:
        self.viewer_canvas = tk.Canvas(parent, bg="#e0e0e0", highlightthickness=0)
        self.viewer_scroll_y = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self.viewer_canvas.yview)
        self.viewer_scroll_x = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=self.viewer_canvas.xview)
        self.viewer_canvas.configure(
            yscrollcommand=self.viewer_scroll_y.set,
            xscrollcommand=self.viewer_scroll_x.set,
        )

        self.viewer_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.viewer_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.viewer_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.viewer_canvas.bind("<MouseWheel>", self._on_viewer_mousewheel)
        self.viewer_canvas.bind("<Configure>", self._on_viewer_configure)
        self._viewer_image_id: Optional[int] = None
        self._viewer_photo: Optional[ImageTk.PhotoImage] = None

        self._show_placeholder()

    def _on_viewer_mousewheel(self, event: tk.Event) -> None:
        if self.pdf_doc is None:
            return
        if event.delta < 0:  # scroll down
            if self.viewer_canvas.yview()[1] >= 0.99:
                if self.current_page < self.page_count - 1:
                    self._show_page(self.current_page + 1)
                return
        else:  # scroll up
            if self.viewer_canvas.yview()[0] <= 0.01:
                if self.current_page > 0:
                    self._show_page(self.current_page - 1)
                    self.viewer_canvas.yview_moveto(1)
                return
        self.viewer_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_viewer_configure(self, event: tk.Event) -> None:  # noqa: ARG002
        # Re-fit current page when canvas is resized
        if self.pdf_doc is not None:
            self._show_page(self.current_page)

    def _show_placeholder(self) -> None:
        self.viewer_canvas.delete("all")
        self._viewer_image_id = None
        self._viewer_photo = None
        cw = self.viewer_canvas.winfo_width()
        ch = self.viewer_canvas.winfo_height()
        self.viewer_canvas.create_text(
            max(cw // 2, 100), max(ch // 2, 50),
            text="No PDF loaded.\nUse File ▸ Open... (Ctrl+O) to open a PDF.",
            fill="#666666", font=("Segoe UI", 12), justify=tk.CENTER,
        )

    # ------------------------------------------------------------------
    # Selection panel
    # ------------------------------------------------------------------

    def _build_selection_panel(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Page Selection", padding=(8, 6))
        frame.pack(fill=tk.X, padx=5, pady=(5, 2))

        # Row 0: Single Page radio + entry
        self.rb_single = ttk.Radiobutton(
            frame, text="Single Page", variable=self.var_sel_mode, value="single",
            command=self._on_mode_changed,
        )
        self.rb_single.grid(row=0, column=0, sticky=tk.W, pady=2)
        self.entry_single = ttk.Entry(frame, textvariable=self.var_single_page, width=6)
        self.entry_single.grid(row=0, column=1, sticky=tk.W, padx=(8, 0), pady=2)

        # Row 1: Range radio + from / to entries
        self.rb_range = ttk.Radiobutton(
            frame, text="Page Range", variable=self.var_sel_mode, value="range",
            command=self._on_mode_changed,
        )
        self.rb_range.grid(row=1, column=0, sticky=tk.W, pady=2)

        range_inner = ttk.Frame(frame)
        range_inner.grid(row=1, column=1, sticky=tk.W, padx=(8, 0), pady=2)
        ttk.Label(range_inner, text="From").pack(side=tk.LEFT)
        self.entry_range_start = ttk.Entry(range_inner, textvariable=self.var_range_start, width=6)
        self.entry_range_start.pack(side=tk.LEFT, padx=4)
        ttk.Label(range_inner, text="To").pack(side=tk.LEFT)
        self.entry_range_end = ttk.Entry(range_inner, textvariable=self.var_range_end, width=6)
        self.entry_range_end.pack(side=tk.LEFT, padx=4)

        # Row 2: Buttons (stacked vertically for sidebar)
        btn_frame = ttk.Frame(frame)
        btn_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.btn_preview = ttk.Button(btn_frame, text="Preview Selected", command=self.preview_selection)
        self.btn_preview.pack(fill=tk.X, pady=(0, 4))
        self.btn_cut = ttk.Button(btn_frame, text="Cut & Save", command=self.cut_and_save)
        self.btn_cut.pack(fill=tk.X)
        self.btn_cut.configure(state=tk.DISABLED)

        self._on_mode_changed()

    def _on_mode_changed(self) -> None:
        mode = self.var_sel_mode.get()
        if mode == "single":
            self.entry_single.configure(state=tk.NORMAL)
            self.entry_range_start.configure(state=tk.DISABLED)
            self.entry_range_end.configure(state=tk.DISABLED)
        else:
            self.entry_single.configure(state=tk.DISABLED)
            self.entry_range_start.configure(state=tk.NORMAL)
            self.entry_range_end.configure(state=tk.NORMAL)
        self.has_valid_preview = False
        self.btn_cut.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Preview panel
    # ------------------------------------------------------------------

    def _build_preview_panel(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Preview", padding=(5, 4))
        frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=(2, 5))
        self.preview_grid = ScrollableThumbnailGrid(frame)
        self.preview_grid.pack(fill=tk.BOTH, expand=True)
        hint = ttk.Label(frame, text="点击缩略图可查看大图", foreground="#888888")
        hint.pack(side=tk.BOTTOM, pady=(3, 0))

    # ------------------------------------------------------------------
    # Status bar
    # ------------------------------------------------------------------

    def _build_status_bar(self) -> None:
        self.status_label = ttk.Label(
            self.root, textvariable=self.var_status, relief=tk.SUNKEN, anchor=tk.W, padding=(6, 2),
        )
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X)

    # ------------------------------------------------------------------
    # Accelerators
    # ------------------------------------------------------------------

    def _bind_accelerators(self) -> None:
        self.root.bind("<Control-o>", lambda e: self.open_pdf())
        self.root.bind("<Control-w>", lambda e: self.close_pdf())
        self.root.bind("<Control-q>", lambda e: self._on_close())
        self.root.bind("<Left>", lambda e: self.go_prev())
        self.root.bind("<Right>", lambda e: self.go_next())

    # ==================================================================
    # PDF open / close / navigation
    # ==================================================================

    def open_pdf(self) -> None:
        filepath = filedialog.askopenfilename(
            title="Open PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if not filepath:
            return

        self.close_pdf()

        try:
            self.pdf_doc = PdfDocument(filepath)
            self.page_count = self.pdf_doc.page_count
            self.current_page = 0
            self._update_title()
            self._update_nav_state()
            self._show_page(0)
            self.var_status.set(f"Opened: {os.path.basename(filepath)} | {self.page_count} pages")
        except Exception as exc:
            self._show_error(f"Failed to open PDF:\n{exc}")
            self.pdf_doc = None

    def close_pdf(self) -> None:
        if self.pdf_doc is not None:
            self.pdf_doc.close()
            self.pdf_doc = None
        self.page_count = 0
        self.current_page = 0
        self.has_valid_preview = False
        self._clear_viewer()
        self.preview_grid.clear()
        self.var_single_page.set("")
        self.var_range_start.set("")
        self.var_range_end.set("")
        self.var_page_entry.set("")
        self.var_page_total.set("of 0")
        self.var_status.set("Ready")
        self._update_title()
        self._update_nav_state()
        self.btn_cut.configure(state=tk.DISABLED)

    def _show_page(self, page_num: int) -> None:
        if self.pdf_doc is None or self.page_count == 0:
            self._show_placeholder()
            return
        page_num = max(0, min(page_num, self.page_count - 1))
        self.current_page = page_num
        try:
            # Zoom 1.5×: A4 (595×842) → 892×1263, reaching the 900×1260 target
            pil_img = self.pdf_doc.render_page(page_num, zoom=1.5)
        except Exception as exc:
            self._show_error(f"Failed to render page {page_num + 1}:\n{exc}")
            return

        # Center the image in the viewer canvas
        cw = max(self.viewer_canvas.winfo_width(), 50)
        ch = max(self.viewer_canvas.winfo_height(), 50)
        iw, ih = pil_img.width, pil_img.height
        ox = max(0, (cw - iw) // 2)
        oy = max(0, (ch - ih) // 2)

        self._viewer_photo = ImageTk.PhotoImage(pil_img)
        self.viewer_canvas.delete("all")
        self._viewer_image_id = self.viewer_canvas.create_image(ox, oy, anchor=tk.NW, image=self._viewer_photo)
        self.viewer_canvas.configure(scrollregion=(0, 0, max(iw + ox, cw), max(ih + oy, ch)))
        self.viewer_canvas.xview_moveto(0)
        self.viewer_canvas.yview_moveto(0)

        self.var_page_entry.set(str(page_num + 1))
        self.var_page_total.set(f"of {self.page_count}")
        self._update_nav_state()

    def go_prev(self) -> None:
        if self.pdf_doc is None:
            return
        if self.current_page > 0:
            self._show_page(self.current_page - 1)

    def go_next(self) -> None:
        if self.pdf_doc is None:
            return
        if self.current_page < self.page_count - 1:
            self._show_page(self.current_page + 1)

    def _on_page_entry(self, event: tk.Event) -> None:  # noqa: ARG002
        if self.pdf_doc is None:
            return
        try:
            raw = self.var_page_entry.get()
            p = self._normalize_page_input(raw)
            self._show_page(p - 1)  # convert to 0-based
        except ValueError:
            self.var_page_entry.set(str(self.current_page + 1))

    # ==================================================================
    # Selection & preview
    # ==================================================================

    def _normalize_page_input(self, raw: str) -> int:
        """Convert user-entered string to a 1-based page number, applying clamping rules."""
        s = raw.strip()
        if not s:
            raise ValueError("Page number is empty")
        val = int(s)
        if val <= 0:
            return 1
        if self.page_count > 0 and val > self.page_count:
            return self.page_count
        return val

    def preview_selection(self) -> None:
        if self.pdf_doc is None:
            self._show_error("Please open a PDF first.")
            return

        try:
            mode = self.var_sel_mode.get()
            if mode == "single":
                start = end = self._normalize_page_input(self.var_single_page.get())
            else:
                start = self._normalize_page_input(self.var_range_start.get())
                end = self._normalize_page_input(self.var_range_end.get())
        except ValueError:
            self._show_error("Please enter valid page numbers.")
            return

        if start > end:
            self._show_error("Start page must not exceed end page.")
            return

        self.selection_start = start
        self.selection_end = end
        n = end - start + 1

        if n > 50:
            if not messagebox.askyesno(
                "Large Selection",
                f"You selected {n} pages. Rendering preview may take a moment.\n\nContinue?",
            ):
                return

        self.var_status.set(f"Rendering preview ({n} pages)...")
        self.root.update_idletasks()

        self.preview_images.clear()
        for i in range(start - 1, end):
            try:
                img = self.pdf_doc.render_page(i, zoom=0.25)
                self.preview_images.append(img)
            except Exception as exc:
                self._show_error(f"Failed to render page {i + 1}:\n{exc}")
                self.var_status.set("Preview aborted")
                return

        self.preview_grid.populate(self.preview_images, on_click=self._open_preview_popup)
        self.has_valid_preview = True
        self.btn_cut.configure(state=tk.NORMAL)
        self.var_status.set(f"Preview: pages {start}–{end} ({n} pages)")

    # ==================================================================
    # Cut & Save
    # ==================================================================

    def cut_and_save(self) -> None:
        if self.pdf_doc is None:
            self._show_error("Please open a PDF first.")
            return
        if not self.has_valid_preview:
            self._show_error("Please preview the selection first.")
            return

        base = os.path.splitext(os.path.basename(self.pdf_doc.filepath))[0]
        dir_ = os.path.dirname(self.pdf_doc.filepath)
        output = os.path.join(dir_, f"{base}_cut_{self.selection_start}_{self.selection_end}.pdf")

        try:
            saved = self.pdf_doc.save_selection(
                self.selection_start - 1,
                self.selection_end - 1,
                output,
            )
            messagebox.showinfo("PDF Saved", f"File saved successfully!\n\n{saved}")
            self.var_status.set(f"Saved: {saved}")
        except PermissionError:
            self._show_error("Cannot write to the target location.\nThe file may be open in another application.")
        except Exception as exc:
            self._show_error(f"Failed to save PDF:\n{exc}")

    def _open_preview_popup(self, index: int) -> None:
        """Open a Toplevel showing a large preview of the selected page, with keyboard navigation."""
        if self.pdf_doc is None or not self.preview_images:
            return

        total = len(self.preview_images)
        page_1based = self.selection_start + index
        win = tk.Toplevel(self.root)
        win.title(f"Preview — Page {page_1based}")
        win.geometry("1000x1250")
        win.minsize(500, 600)
        win.transient(self.root)
        win.grab_set()

        # --- navigation bar ---
        nav = ttk.Frame(win, padding=(8, 6))
        nav.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(nav, text="◀ Prev", command=lambda: _nav(-1)).pack(side=tk.LEFT, padx=2)
        self._popup_page_label = ttk.Label(nav, text=f"Page {page_1based} of {self.selection_end}")
        self._popup_page_label.pack(side=tk.LEFT, padx=12)
        ttk.Button(nav, text="Next ▶", command=lambda: _nav(1)).pack(side=tk.LEFT, padx=2)
        ttk.Label(nav, text="← → 方向键可切换预览页", foreground="#888888").pack(side=tk.LEFT, padx=16)
        ttk.Button(nav, text="Close (Esc)", command=win.destroy).pack(side=tk.RIGHT)

        # --- canvas for large image ---
        canvas = tk.Canvas(win, bg="#e0e0e0", highlightthickness=0)
        scroll_y = ttk.Scrollbar(win, orient=tk.VERTICAL, command=canvas.yview)
        scroll_x = ttk.Scrollbar(win, orient=tk.HORIZONTAL, command=canvas.xview)
        canvas.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        def _show(idx: int) -> None:
            nonlocal index
            index = max(0, min(idx, total - 1))
            pb = self.selection_start + index
            try:
                pil_img = self.pdf_doc.render_page(pb - 1, zoom=1.5)
            except Exception as exc:
                self._show_error(f"Failed to render page {pb}:\n{exc}")
                return
            # Fit image to popup canvas (950×1050), centering the result
            win.update_idletasks()
            cw = max(canvas.winfo_width(), 50)
            ch = max(canvas.winfo_height(), 50)
            iw, ih = pil_img.width, pil_img.height
            scale = min((cw - 4) / iw, (ch - 4) / ih, 1.0)
            if scale < 1.0:
                pil_img = pil_img.resize((int(iw * scale), int(ih * scale)), Image.LANCZOS)
                iw, ih = pil_img.width, pil_img.height
            ox = max(0, (cw - iw) // 2)
            oy = max(0, (ch - ih) // 2)
            self._popup_photo = ImageTk.PhotoImage(pil_img)
            canvas.delete("all")
            canvas.create_image(ox, oy, anchor=tk.NW, image=self._popup_photo)
            canvas.configure(scrollregion=(0, 0, max(iw + ox, cw), max(ih + oy, ch)))
            self._popup_page_label.configure(text=f"Page {pb} of {self.selection_end}")
            win.title(f"Preview — Page {pb}")

        def _nav(delta: int) -> None:
            new_idx = index + delta
            if 0 <= new_idx < total:
                _show(new_idx)

        # keyboard bindings
        win.bind("<Left>", lambda e: _nav(-1))
        win.bind("<Right>", lambda e: _nav(1))
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        win.after(50, lambda: _show(index))

    def _update_nav_state(self) -> None:
        has_doc = self.pdf_doc is not None and self.page_count > 0
        state = tk.NORMAL if has_doc else tk.DISABLED
        self.btn_prev.configure(state=state)
        self.btn_next.configure(state=state)
        self.entry_page.configure(state=state)

    def _update_title(self) -> None:
        if self.pdf_doc is not None:
            name = os.path.basename(self.pdf_doc.filepath)
            self.root.title(f"PDF Cutter — {name}")
        else:
            self.root.title("PDF Cutter")

    def _clear_viewer(self) -> None:
        self._show_placeholder()

    def _show_error(self, message: str) -> None:
        messagebox.showerror("Error", message, parent=self.root)

    def _on_close(self) -> None:
        self.close_pdf()
        self.root.destroy()

    # ==================================================================
    # Entry point
    # ==================================================================

    def run(self) -> None:
        self.root.mainloop()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    PdfCutterApp().run()
