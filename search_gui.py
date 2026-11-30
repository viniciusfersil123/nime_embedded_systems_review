#!/usr/bin/env python3
"""Simple desktop interface for searching NIME paper records."""

import subprocess
import sys
import json
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk


BASE_DIR = Path(__file__).resolve().parent
SEARCH_SCRIPT = BASE_DIR / "search_papers.py"
DEFINITIVE_PATH = BASE_DIR / "definitive_selection" / "selected_papers.json"
UNCHECKED = "☐"
CHECKED = "☑"


class SearchApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("NIME Papers Search")
        self.geometry("1050x650")
        self.minsize(760, 450)

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Word or phrase to search:").pack(anchor="w")
        self.term_entry = ttk.Entry(frame, width=55)
        self.term_entry.pack(fill="x", pady=(6, 14))
        self.term_entry.bind("<Return>", lambda _event: self.search())

        options = ttk.Frame(frame)
        options.pack(fill="x", pady=(0, 12))
        self.case_sensitive = tk.BooleanVar(value=False)
        self.exact_match = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options,
            text="Case sensitive",
            variable=self.case_sensitive,
        ).pack(side="left")
        ttk.Checkbutton(
            options,
            text="Exact match",
            variable=self.exact_match,
        ).pack(side="left", padx=(20, 0))

        self.search_button = ttk.Button(frame, text="Search", command=self.search)
        self.search_button.pack(anchor="e")

        self.status = ttk.Label(frame, text="Results will be saved in the output folder.")
        self.status.pack(anchor="w", pady=(14, 0))

        table_frame = ttk.Frame(frame)
        table_frame.pack(fill="both", expand=True, pady=(12, 0))
        columns = ("selected", "year", "title", "author")
        self.results_table = ttk.Treeview(
            table_frame, columns=columns, show="headings", selectmode="browse"
        )
        self.results_table.heading("selected", text="Select")
        self.results_table.heading("year", text="Year")
        self.results_table.heading("title", text="Title")
        self.results_table.heading("author", text="Author")
        self.results_table.column("selected", width=42, minwidth=42, stretch=False, anchor="center")
        self.results_table.column("year", width=75, minwidth=60, stretch=False)
        self.results_table.column("title", width=480, minwidth=220)
        self.results_table.column("author", width=260, minwidth=130)

        vertical_scroll = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.results_table.yview
        )
        horizontal_scroll = ttk.Scrollbar(
            table_frame, orient="horizontal", command=self.results_table.xview
        )
        self.results_table.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set,
        )
        self.results_table.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.results_table.bind("<Double-1>", self.show_selected_record)
        self.results_table.bind("<Button-1>", self.toggle_checkbox)

        self.add_selection_button = ttk.Button(
            frame,
            text="Add to definitive selection",
            command=self.add_checked_records,
        )
        self.add_selection_button.pack(anchor="e", pady=(8, 0))

        ttk.Label(frame, text="Select a row and double-click to view all record fields:").pack(
            anchor="w", pady=(8, 0)
        )
        self.term_entry.focus_set()

    def show_selected_record(self, _event=None) -> None:
        selection = self.results_table.selection()
        if not selection:
            return
        record = getattr(self, "records_by_iid", {}).get(selection[0])
        if record is None:
            return

        details = tk.Toplevel(self)
        details.title(str(record.get("title") or "Paper details"))
        details.geometry("800x550")
        text = tk.Text(details, wrap="word", padx=10, pady=10)
        scrollbar = ttk.Scrollbar(details, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.insert("1.0", json.dumps(record, ensure_ascii=False, indent=2))
        text.configure(state="disabled")

    def toggle_checkbox(self, event) -> None:
        if self.results_table.identify_region(event.x, event.y) != "cell":
            return
        if self.results_table.identify_column(event.x) != "#1":
            return
        iid = self.results_table.identify_row(event.y)
        if iid:
            values = list(self.results_table.item(iid, "values"))
            values[0] = UNCHECKED if values[0] == CHECKED else CHECKED
            self.results_table.item(iid, values=values)
        return "break"

    @staticmethod
    def _record_identity(record: dict) -> str:
        doi = str(record.get("doi") or "").strip().casefold()
        if doi:
            return f"doi:{doi.removeprefix('https://doi.org/').removeprefix('http://doi.org/')}"
        key = str(record.get("ID") or "").strip().casefold()
        if key:
            return f"id:{key}"
        return "paper:" + "|".join(
            str(record.get(field) or "").strip().casefold()
            for field in ("title", "year", "author")
        )

    def add_checked_records(self) -> None:
        selected = [
            self.records_by_iid[iid]
            for iid in self.results_table.get_children()
            if self.results_table.item(iid, "values")[0] == CHECKED
            and iid in self.records_by_iid
        ]
        if not selected:
            messagebox.showinfo("Definitive selection", "Select at least one paper.")
            return

        try:
            DEFINITIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
            if DEFINITIVE_PATH.exists():
                with DEFINITIVE_PATH.open(encoding="utf-8") as file:
                    definitive = json.load(file)
                if not isinstance(definitive, list):
                    raise ValueError("The definitive JSON file must contain a list.")
            else:
                definitive = []

            identities = {
                self._record_identity(record)
                for record in definitive
                if isinstance(record, dict)
            }
            added = 0
            for record in selected:
                identity = self._record_identity(record)
                if identity not in identities:
                    definitive.append(record)
                    identities.add(identity)
                    added += 1

            with DEFINITIVE_PATH.open("w", encoding="utf-8") as file:
                json.dump(definitive, file, ensure_ascii=False, indent=2)
                file.write("\n")
            self.populate_results([self.records_by_iid[iid] for iid in self.results_table.get_children()])
            self.status.configure(text=f"Added {added} paper(s) to the definitive selection.")
            messagebox.showinfo(
                "Definitive selection",
                f"Added {added} paper(s). Total: {len(definitive)}.\n{DEFINITIVE_PATH}",
            )
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not save selection", str(error))

    def search(self) -> None:
        term = self.term_entry.get().strip()
        if not term:
            messagebox.showinfo("Search", "Please enter a word or phrase.")
            self.term_entry.focus_set()
            return

        self.search_button.configure(state="disabled")
        self.status.configure(text="Searching…")
        self.update_idletasks()

        try:
            command = [sys.executable, str(SEARCH_SCRIPT), term]
            if self.case_sensitive.get():
                command.append("--case-sensitive")
            if self.exact_match.get():
                command.append("--exact")
            result = subprocess.run(
                command,
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode == 0:
                output = result.stdout.strip()
                output_path = BASE_DIR / "output" / f"resultados_{self._filename_term(term)}.json"
                try:
                    with output_path.open(encoding="utf-8") as file:
                        records = json.load(file)
                except (OSError, json.JSONDecodeError) as error:
                    self.status.configure(text="Search finished, but results could not be displayed.")
                    messagebox.showerror("Could not load results", str(error))
                    return
                self.populate_results(records)
                self.status.configure(text=output or "Search complete.")
            else:
                detail = result.stderr.strip() or result.stdout.strip() or "Unknown error."
                self.status.configure(text="Search failed.")
                messagebox.showerror("Search failed", detail)
        except OSError as error:
            self.status.configure(text="Could not run the search script.")
            messagebox.showerror("Could not run search", str(error))
        finally:
            self.search_button.configure(state="normal")

    @staticmethod
    def _filename_term(term: str) -> str:
        import re

        filename_term = re.sub(r"[^\w.-]+", "_", term, flags=re.UNICODE).strip("._")
        return (filename_term[:80] or "vazio")

    def populate_results(self, records: list) -> None:
        self.results_table.delete(*self.results_table.get_children())
        self.records_by_iid = {}
        definitive_ids = set()
        try:
            if DEFINITIVE_PATH.exists():
                with DEFINITIVE_PATH.open(encoding="utf-8") as file:
                    definitive = json.load(file)
                if isinstance(definitive, list):
                    definitive_ids = {
                        self._record_identity(record)
                        for record in definitive
                        if isinstance(record, dict)
                    }
        except (OSError, json.JSONDecodeError):
            pass
        for record in records:
            if not isinstance(record, dict):
                continue
            iid = self.results_table.insert(
                "",
                "end",
                values=(
                    CHECKED if self._record_identity(record) in definitive_ids else UNCHECKED,
                    record.get("year", ""),
                    record.get("title", ""),
                    record.get("author", ""),
                ),
            )
            self.records_by_iid[iid] = record


if __name__ == "__main__":
    SearchApp().mainloop()
