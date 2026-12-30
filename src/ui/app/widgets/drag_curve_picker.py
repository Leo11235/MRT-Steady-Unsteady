"""
The drag coefficient's row, v1.6.14:

    Drag coefficient (low speed)  [ entry ........ ]  or  [ Import drag curve  v ]

The dropdown's first entry, "Import drag curve", means no curve: the number on
the left is used. "Import new curve…" opens a file window and reads the CSV
(an OpenRocket simulation export or a Mach, Cd table, see
CV6_trajectory.read_drag_curve_file). Every curve imported before is listed
below those two, from user_data/drag_curves. While a curve is chosen the entry
is grayed out and left out of the config; picking "Import drag curve" again
brings it back.

The picker sits in self.fields like any other field (path
"CV6_trajectory.rocket_drag_curve"), so saving, loading and resetting the form
need nothing special. Its value is the curve itself, {"name", "points"}, which
is how a preset carries its curve to another computer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

import customtkinter as ctk

from src.ui.app import backend_bridge, theme
from src.ui.app.field_registry import FieldSpec
from src.ui.app.widgets.form_field import LabeledField
from src.ui.app.widgets.tooltip import Tooltip


NO_CURVE = "Import drag curve"
IMPORT_CURVE = "Import new curve…"


class DragCoefficientField(LabeledField):
    """The drag coefficient entry. While a curve is chosen it is grayed out and writes a blank."""

    curve_active = False

    def set_curve_active(self, active: bool) -> None:
        self.curve_active = active
        self.set_locked(active)

    def to_pair(self) -> list:
        pair = super().to_pair()
        return [None, self.unit] if self.curve_active else pair


class DragCurvePicker(ctk.CTkFrame):
    """ "or" and the dropdown, packed into the drag coefficient's row.

    v1.6.16: no private names that tkinter or customtkinter widgets already use. In 1.6.14 a method called _options
    replaced tkinter.Misc._options, which configure() and pack() call, and the Unsteady page failed to open.
    """

    depends_on_sibling = False

    def __init__(self, master, spec: FieldSpec, *,
                 on_change: Optional[Callable[[], None]] = None,
                 on_error: Optional[Callable[[str], None]] = None) -> None:
        super().__init__(master, fg_color="transparent")
        self.spec = spec
        self.key = spec.key
        self._curve: Optional[dict] = None
        self._on_change = on_change
        self._on_error = on_error
        self._locked = False
        # How the page puts it back when the model shows it again: right after the entry.
        self.pack_kwargs = {"side": "left", "padx": (theme.PAD_S, 0)}

        ctk.CTkLabel(self, text="or", width=24,
                     text_color=theme.TEXT_MUTED).pack(side="left", padx=(0, theme.PAD_S))
        self.var = ctk.StringVar(value=NO_CURVE)
        self._menu = ctk.CTkOptionMenu(self, variable=self.var, values=self._menu_values(),
                                       command=self._on_pick, width=230, dynamic_resizing=False)
        self._menu.pack(side="left")
        Tooltip(self._menu, spec.help)

    # ---- the dropdown ------------------------------------------------

    def _menu_values(self) -> list[str]:
        return [NO_CURVE, IMPORT_CURVE, *backend_bridge.drag_curve_names()]

    def _show_current(self) -> None:
        self.var.set(self._curve["name"] if self._curve else NO_CURVE)

    def _on_pick(self, choice: str) -> None:
        if choice == NO_CURVE:
            self._choose(None)
        elif choice == IMPORT_CURVE:
            self._import_file()
        else:
            try:
                self._choose(backend_bridge.load_drag_curve(choice))
            except (OSError, ValueError) as exc:
                self._import_failed(str(exc))

    def _import_file(self) -> None:
        from tkinter import filedialog
        chosen = filedialog.askopenfilename(
            parent=self.winfo_toplevel(), title="Import a drag curve",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not chosen:
            self._show_current()        # cancelled: back to what it showed
            return
        try:
            curve = backend_bridge.import_drag_curve(Path(chosen))
        except (OSError, ValueError) as exc:
            self._import_failed(str(exc))
            return
        self._menu.configure(values=self._menu_values())
        self._choose(curve)

    def _import_failed(self, message: str) -> None:
        self._show_current()
        if self._on_error is not None:
            self._on_error(message)

    def _choose(self, curve: Optional[dict]) -> None:
        self._curve = curve
        self._show_current()
        if self._on_change is not None:
            self._on_change()

    @property
    def has_curve(self) -> bool:
        return self._curve is not None

    # ---- the field interface the page uses ---------------------------

    def to_pair(self) -> Optional[dict]:
        return self._curve

    def from_pair(self, value) -> None:
        """A preset's curve: listed in the dropdown (added to user_data/drag_curves if it isn't there) and chosen"""
        if not (isinstance(value, dict) and value.get("points")):
            self._choose(None)
            return
        try:
            name = backend_bridge.save_drag_curve(value)
        except (OSError, ValueError, KeyError, TypeError):
            # a broken curve still loads, so the run's validation can say what is wrong with it
            name = str(value.get("name") or "drag curve")
        self._menu.configure(values=self._menu_values())
        self._choose({"name": name, "points": value["points"]})

    def get_text(self) -> str:
        return self._curve["name"] if self._curve else ""

    def is_blank(self) -> bool:
        return self._curve is None

    def clear(self) -> None:
        self._choose(None)

    def reset_to_default(self) -> None:
        self._choose(None)

    def set_system(self, system: str) -> None:
        pass                            # a curve has no units to convert

    def mark_invalid(self, invalid: bool = True) -> None:
        pass

    def set_locked(self, locked: bool) -> None:
        self._locked = locked
        self._menu.configure(state="disabled" if locked else "normal")

    @property
    def is_locked(self) -> bool:
        return self._locked
