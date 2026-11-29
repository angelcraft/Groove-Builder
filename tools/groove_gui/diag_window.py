"""tkinter window for the DIAGNOSTIC mode (GE-155). Separate from the normal installer window on purpose."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import controller as ctl


class DiagWindow(ttk.Frame):
    def __init__(self, master, confirm=None, ask_file=None, ask_dir=None):
        super().__init__(master, padding=10)
        self.master = master
        self.confirm = confirm or (lambda t, m: messagebox.askyesno(t, m, parent=master))
        self.ask_file = ask_file or (lambda: filedialog.askopenfilename(
            parent=master, title="Paquete .groove sintético", filetypes=[("Paquetes Groove", "*.groove")]))
        self.ask_dir = ask_dir or (lambda: filedialog.askdirectory(parent=master, title="Raíz de la tarjeta SD"))
        self.sd, self.pa, self.pb, self.inv = (tk.StringVar() for _ in range(4))
        self.remove_logs = tk.BooleanVar(value=False)
        master.title("Groove Installer — MODO DIAGNÓSTICO (BORRADOR)")
        self.grid(sticky="nsew")
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        ttk.Label(self, text=ctl.DIAG_WARNING, wraplength=640, foreground="#8a0000").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        for r, (txt, var, kind) in enumerate((("Raíz de la SD", self.sd, "dir"), ("Paquete A", self.pa, "file"),
                                              ("Paquete B (opcional)", self.pb, "file"),
                                              ("Inventario (para retirar)", self.inv, "file")), 1):
            ttk.Label(self, text=txt).grid(row=r, column=0, sticky="w")
            ttk.Entry(self, textvariable=var).grid(row=r, column=1, sticky="ew", padx=4)
            ttk.Button(self, text="Examinar...", command=lambda v=var, k=kind: self.pick(v, k)).grid(row=r, column=2)
        box = ttk.Frame(self)
        box.grid(row=5, column=0, columnspan=3, sticky="w", pady=6)
        for txt, cmd in (("Instalar diagnóstico", self.on_install), ("Estado", self.on_status),
                         ("Retirar (solo lo inventariado)", self.on_uninstall), ("Recuperar", self.on_recover)):
            ttk.Button(box, text=txt, command=cmd).pack(side="left", padx=4)
        ttk.Checkbutton(self, text="Al retirar, borrar también los logs ya copiados al PC",
                        variable=self.remove_logs).grid(row=6, column=0, columnspan=3, sticky="w")
        self.log = tk.Text(self, height=14, wrap="word", state="disabled")
        self.log.grid(row=7, column=0, columnspan=3, sticky="nsew")
        self.rowconfigure(7, weight=1)

    def pick(self, var, kind):
        v = self.ask_dir() if kind == "dir" else self.ask_file()
        if v:
            var.set(v)

    def write(self, o):
        self.log.configure(state="normal")
        self.log.insert("end", ("✔ " if o.ok else "✖ ") + o.text() + "\n\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.last = o
        return o

    def log_text(self):
        return self.log.get("1.0", "end")

    def _sd(self):
        v = self.sd.get().strip()
        return v or self.write(ctl.Outcome(False, "Falta la raíz de la SD"))

    def on_install(self):
        sd = self._sd()
        if isinstance(sd, ctl.Outcome):
            return sd
        if not self.pa.get().strip():
            return self.write(ctl.Outcome(False, "Falta el paquete A"))
        o = self.write(ctl.diag_install(sd, self.pa.get().strip(), self.pb.get().strip() or None))
        if o.ok:
            self.inv.set(o.data["inventory"])
        return o

    def on_status(self):
        sd = self._sd()
        return sd if isinstance(sd, ctl.Outcome) else self.write(ctl.diag_status(sd, self.inv.get().strip() or None))

    def on_uninstall(self):
        sd = self._sd()
        if isinstance(sd, ctl.Outcome):
            return sd
        if not self.inv.get().strip():
            return self.write(ctl.Outcome(False, "Falta el inventario: sin él no se retira nada"))
        if not self.confirm("Retirar diagnóstico", "Se quitarán solo los archivos del inventario cuyo hash coincida.\n"
                                                     "Si algo no coincide, no se quita nada."):
            return self.write(ctl.Outcome(False, "Cancelado"))
        return self.write(ctl.diag_uninstall(sd, self.inv.get().strip(), remove_logs=self.remove_logs.get()))

    def on_recover(self):
        sd = self._sd()
        return sd if isinstance(sd, ctl.Outcome) else self.write(ctl.diag_recover(sd))
