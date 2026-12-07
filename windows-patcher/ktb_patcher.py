#!/usr/bin/env python3
"""Graphical Windows front-end for the KTB patcher."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from core import PatcherError, build


class PatcherUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title('Kick the Boss 3.0.0 - Patcher')
        root.geometry('740x540')
        root.minsize(680, 480)

        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.source = tk.StringVar()
        self.output = tk.StringVar()
        self.status = tk.StringVar(value='Select the original boss_v2.64.apk')
        self.busy = False

        container = ttk.Frame(root, padding=18)
        container.pack(fill='both', expand=True)
        ttk.Label(container, text='Kick the Boss 3.0.0',
                  font=('Segoe UI', 19, 'bold')).pack(anchor='w')
        ttk.Label(container, text='Convert the original version 2.64 for modern Android',
                  font=('Segoe UI', 10)).pack(anchor='w', pady=(3, 16))

        ttk.Label(container, text='Original APK').pack(anchor='w')
        in_row = ttk.Frame(container)
        in_row.pack(fill='x', pady=(3, 14))
        ttk.Entry(in_row, textvariable=self.source).pack(side='left', fill='x', expand=True)
        ttk.Button(in_row, text='Browse...', command=self.select_input).pack(side='left', padx=(8, 0))

        ttk.Label(container, text='Output APK').pack(anchor='w')
        out_row = ttk.Frame(container)
        out_row.pack(fill='x', pady=(3, 14))
        ttk.Entry(out_row, textvariable=self.output).pack(side='left', fill='x', expand=True)
        ttk.Button(out_row, text='Save as...', command=self.select_output).pack(side='left', padx=(8, 0))

        self.button = ttk.Button(container, text='Build Kick the Boss 3.0.0', command=self.start)
        self.button.pack(anchor='w', pady=(0, 10))
        ttk.Label(container, textvariable=self.status).pack(anchor='w', pady=(0, 4))
        style = ttk.Style(root)
        style.layout('Idle.Horizontal.TProgressbar', [
            ('Horizontal.Progressbar.trough', {'sticky': 'nswe'})
        ])
        self.progress = ttk.Progressbar(
            container,
            mode='determinate',
            maximum=100,
            value=0,
            style='Idle.Horizontal.TProgressbar'
        )
        self.progress.pack(fill='x', pady=(0, 12))
        ttk.Label(container, text='Build log').pack(anchor='w')
        self.log = scrolledtext.ScrolledText(container, height=10, state='disabled',
                                             font=('Consolas', 9), wrap='word')
        self.log.pack(fill='both', expand=True, pady=(3, 6))
        ttk.Label(container, text='You need your own copy of the game to build this port. '
                  'The patcher does not modify data on your phone.', foreground='#666666').pack(anchor='w')
        root.after(100, self.poll)

    def select_input(self) -> None:
        path = filedialog.askopenfilename(title='Original Kick the Boss APK',
                                          filetypes=[('Android APK', '*.apk')])
        if path:
            self.source.set(path)
            if not self.output.get():
                self.output.set(str(Path(path).with_name('Kick the Boss 3.0.0.apk')))

    def select_output(self) -> None:
        path = filedialog.asksaveasfilename(title='Save output APK',
                                            defaultextension='.apk',
                                            initialfile='Kick the Boss 3.0.0.apk',
                                            filetypes=[('Android APK', '*.apk')])
        if path:
            self.output.set(path)

    def append_log(self, text: str) -> None:
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def start(self) -> None:
        if self.busy:
            return
        source = Path(self.source.get().strip())
        target_text = self.output.get().strip()
        if not source.is_file() or not target_text:
            messagebox.showerror('Missing input', 'Select the original APK and an output path.')
            return
        target = Path(target_text)
        if target.exists() and not messagebox.askyesno('Overwrite file',
                                                       f'The file already exists:\n{target}\nOverwrite it?'):
            return
        if source.resolve() == target.resolve():
            messagebox.showerror('Error', 'The original APK cannot be overwritten.')
            return
        self.busy = True
        self.button.configure(state='disabled')
        self.progress.configure(
            style='Horizontal.TProgressbar',
            mode='indeterminate',
            value=0
        )
        self.progress.start(10)
        self.status.set('Checking files…')
        self.append_log('=== NEW BUILD ===')

        def worker() -> None:
            try:
                build(source, target, lambda s: self.events.put(('log', s)))
            except Exception as exc:
                self.events.put(('error', str(exc)))
            else:
                self.events.put(('success', str(target)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'log':
                    self.status.set(value)
                    self.append_log(value)
                elif kind in ('error', 'success'):
                    self.busy = False
                    self.button.configure(state='normal')
                    self.progress.stop()
                    self.progress.configure(
                        mode='determinate',
                        style=('Horizontal.TProgressbar'
                               if kind == 'success'
                               else 'Idle.Horizontal.TProgressbar'),
                        value=100 if kind == 'success' else 0
                    )
                    if kind == 'error':
                        self.status.set('Build failed')
                        self.append_log('ERROR: ' + value)
                        messagebox.showerror('Failed to build APK', value)
                    else:
                        self.status.set('Done!')
                        self.append_log('Output: ' + value)
                        messagebox.showinfo('Done', f'Generated APK:\n{value}\n\n'
                                            'To install future updates, keep your signing key '
                                            'in %LOCALAPPDATA%\\KTBPatcher.')
        except queue.Empty:
            pass
        self.root.after(100, self.poll)


def main() -> None:
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use('vista')
    except tk.TclError:
        pass
    PatcherUI(root)
    root.mainloop()


if __name__ == '__main__':
    main()
