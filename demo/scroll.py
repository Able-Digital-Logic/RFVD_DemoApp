"""Scroll areas: a page that is larger than the window gets scroll bars; tables and lists get their own."""
import tkinter as tk
from tkinter import ttk

NO_PAGE_SCROLL = ("Treeview", "Listbox", "Text", "TCombobox")      # these scroll themselves


class ScrollArea(ttk.Frame):
    """Holds one page in `body`. When the window is at least min_w x min_h, the page fills it and no scroll
    bar shows. When the window is smaller, the page keeps min_w x min_h and the scroll bars appear.
    The mouse wheel scrolls up and down, Shift + wheel scrolls left and right."""

    def __init__(self, master, min_w=1150, min_h=700, **kw):
        super().__init__(master, **kw)
        self.min_w, self.min_h = min_w, min_h
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=ttk.Style().lookup("TFrame", "background") or "#f6f6f6")
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.hsb = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)
        self.body = ttk.Frame(self.canvas)
        self.win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self._need_v = self._need_h = False
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _resize(self, ev):
        w, h = max(ev.width, self.min_w), max(ev.height, self.min_h)
        self.canvas.itemconfigure(self.win, width=w, height=h)
        self.canvas.configure(scrollregion=(0, 0, w, h))
        need_v, need_h = ev.height < self.min_h, ev.width < self.min_w
        if need_v != self._need_v:
            self._need_v = need_v
            if need_v:
                self.vsb.grid(row=0, column=1, sticky="ns")
            else:
                self.vsb.grid_remove()
                self.canvas.yview_moveto(0)
        if need_h != self._need_h:
            self._need_h = need_h
            if need_h:
                self.hsb.grid(row=1, column=0, sticky="ew")
            else:
                self.hsb.grid_remove()
                self.canvas.xview_moveto(0)

    # ---- mouse wheel (Windows and macOS: <MouseWheel>; Linux: buttons 4 and 5)
    def _bind_wheel(self, _e=None):
        self.bind_all("<MouseWheel>", self._wheel)
        self.bind_all("<Shift-MouseWheel>", self._wheel_x)
        self.bind_all("<Button-4>", lambda e: self._scroll(e, -1))
        self.bind_all("<Button-5>", lambda e: self._scroll(e, 1))

    def _unbind_wheel(self, _e=None):
        for seq in ("<MouseWheel>", "<Shift-MouseWheel>", "<Button-4>", "<Button-5>"):
            self.unbind_all(seq)

    def _owns(self, widget):
        return widget.winfo_class() not in NO_PAGE_SCROLL

    def _wheel(self, e):
        self._scroll(e, -1 if e.delta > 0 else 1)

    def _scroll(self, e, step):
        if self._need_v and self._owns(e.widget):
            self.canvas.yview_scroll(step * 3, "units")

    def _wheel_x(self, e):
        if self._need_h and self._owns(e.widget):
            self.canvas.xview_scroll((-1 if e.delta > 0 else 1) * 3, "units")


def scrolled_tree(parent, **kw):
    """A Treeview with its own vertical scroll bar. Returns (frame to pack, tree)."""
    f = ttk.Frame(parent, style=kw.pop("frame_style", "Card.TFrame"))
    tree = ttk.Treeview(f, **kw)
    sb = ttk.Scrollbar(f, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    tree.pack(side="left", fill="both", expand=True)
    return f, tree


def scrolled_listbox(parent, **kw):
    f = ttk.Frame(parent, style="Card.TFrame")
    lb = tk.Listbox(f, **kw)
    sb = ttk.Scrollbar(f, orient="vertical", command=lb.yview)
    lb.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    lb.pack(side="left", fill="both", expand=True)
    return f, lb
