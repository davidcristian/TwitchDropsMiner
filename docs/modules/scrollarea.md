# `scrollarea.py`

**Purpose.** The Inventory and Settings tabs show content that can be larger than the window, on a `tk.Canvas`
with two scroll bars. `ScrollArea` holds that canvas, its bars and its mouse wheel binding, so both tabs share
one implementation ([gui.md](gui.md#the-window)). The module also holds the two size calculations behind it as
functions of plain numbers, which `tests/test_scrollarea.py` runs without a display. Its other tests open
windows, so `just check` runs them under `xvfb-run` on Linux.

## Public contract

- `Size(width, height)` is a named tuple of pixels.
- `needed_bars(content, space, bars)` returns whether the horizontal and the vertical bar are needed, as a
  tuple of two booleans. `space` is the size with no bar shown, and `bars` is the width of the vertical bar and
  the height of the horizontal one. A bar is needed when the content is larger than the space along its axis,
  or larger than the space that the other bar leaves.
- `fitted_size(wanted, smallest, largest)` returns `wanted` cut to `largest` on each axis, and never below
  `smallest`. `GUIManager._fit_to_screen` uses it for the window size at start.
- `ScrollArea(master, *, row, fit=False)` grids the canvas in column 0 and row `row` of `master`, the
  horizontal bar below it and the vertical bar to its right, and gives that row and column the weight 1.
  - `update_region()` places the content and sets the scroll region. It runs when the canvas changes size. The
    Inventory tab also calls it after it adds or filters campaigns.
  - `configure_theme(bg=...)` sets the canvas background, which ttk styles do not reach.
  - While the pointer is over the canvas, the area binds the events that `wheel_events` returns with
    `bind_all`, and `wheel_scroll` gives the axis and direction ([mousewheel.md](mousewheel.md)). A wheel turn
    over a widget whose class is in `OWN_WHEEL_CLASSES` (`Listbox`, `Text`, `Treeview`, `TCombobox`) does not
    scroll the area, because Tk's own bindings scroll that widget or change its value.
- Without `fit`, as on the Inventory tab, the canvas has Tk's default size and border, both bars always show, and
  the content is a stack of rows from the top left corner, each as wide as the widest one shown:
  - `add_row(**options)` returns a new `ttk.Frame` below the other rows, `show_row(frame, shown)` shows or hides
    one, both from the next `update_region()` on, `row_shown(frame)` returns which, and `clear_rows()` destroys
    them all.
  - Each row is its own canvas item. ttk draws a frame into a pixmap of the frame's size, and X11 ends the app
    with `BadAlloc` for one over 32767 pixels, so one frame around all campaigns fails with a large inventory.
- With `fit`, as on the Settings tab, the caller builds the content inside the frame `inner`:
  - The canvas has no border and requests the size of `inner`, so a window that follows its requested size
    shows all the content and no bar.
  - In a smaller window, each bar shows only when `needed_bars` says so. The area decides when the canvas or
    `inner` changes size and when the canvas is mapped, and not before the canvas is first mapped, because it
    has no size to compare with until then.
  - Content smaller than the canvas is centered in it, and the scroll region is the larger of the canvas and
    the content on each axis.
  - `collapsed()` is a context manager. Inside the `with` block the canvas requests 1 by 1 pixels, so the
    window's requested size leaves the content out. `MinimumSize` measures inside it.
- `MinimumSize(window, content, watched, shrink)` sets the minimum size of the window `window`, which holds the
  frame `content` through `grid`. `GUIManager` uses one ([gui.md](gui.md#the-theme-and-dark-mode)).
  - `measure()` enters the context manager that each function in `shrink` returns, such as `collapsed`, and
    sets the minimum to the size that `content` requests inside them. Grid propagation of `window` is off
    meanwhile, so a window that follows its requested size keeps its size during the measurement.
  - `follow()` calls `measure()` when one of the widgets in `watched` requests a size other than at the last
    measurement. Tk sends no event for a new requested size, so the caller runs it often. A change of the
    window's size alone changes no requested size, so a user who resizes the window does not start a
    measurement.

**Dependencies.** Repo modules: `mousewheel`. Standard library: `tkinter`.
