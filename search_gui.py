#!/usr/bin/env python3
"""Simple desktop interface for searching NIME paper records."""

import subprocess
import sys
import json
import math
import re
import shutil
import webbrowser
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import messagebox, ttk


BASE_DIR = Path(__file__).resolve().parent
SEARCH_SCRIPT = BASE_DIR / "search_papers.py"
DEFINITIVE_PATH = BASE_DIR / "definitive_selection" / "selected_papers.json"
EXCLUSION_TERMS_PATH = BASE_DIR / "definitive_selection" / "negative_terms.json"
EXCLUDED_RECORDS_PATH = BASE_DIR / "definitive_selection" / "excluded_papers.json"
REVIEW_PATH = BASE_DIR / "to_be_reviewed" / "papers_to_review.json"
UNCHECKED = "☐"
CHECKED = "☑"


class SearchApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("NIME Papers Search")
        self.geometry("1050x650")
        self.minsize(760, 450)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        frame = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(frame, text="Search")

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
        columns = ("selected", "saved_status", "year", "title", "author", "url")
        self.results_table = ttk.Treeview(
            table_frame, columns=columns, show="headings", selectmode="browse"
        )
        self.results_table.heading("selected", text="Select")
        self.results_table.heading("saved_status", text="Saved status")
        self.results_table.heading("year", text="Year")
        self.results_table.heading("title", text="Title")
        self.results_table.heading("author", text="Author")
        self.results_table.heading("url", text="Article URL (click to open)")
        self.results_table.column("selected", width=42, minwidth=42, stretch=False, anchor="center")
        self.results_table.column("saved_status", width=155, minwidth=130, stretch=False)
        self.results_table.column("year", width=75, minwidth=60, stretch=False)
        self.results_table.column("title", width=480, minwidth=220)
        self.results_table.column("author", width=260, minwidth=130)
        self.results_table.column("url", width=360, minwidth=220)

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
        self.results_table.bind("<Button-1>", self.handle_table_click)

        self.collection_records_by_table = {}
        self.collection_sort = {}
        self.selected_undo_stack = []
        self.selected_table = self._create_collection_tab("Selected")
        self.review_table = self._create_collection_tab("To Review")
        self.tfidf_table = self._create_tfidf_tab()
        self.bind_all("<Control-f>", self._focus_tfidf_find)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        selection_buttons = ttk.Frame(frame)
        selection_buttons.pack(anchor="e", pady=(8, 0))
        self.add_selection_button = ttk.Button(
            selection_buttons,
            text="⭐ Add selected to definitive selection",
            command=self.add_checked_records,
        )
        self.add_selection_button.pack(side="left", padx=(0, 8))
        self.add_review_button = ttk.Button(
            selection_buttons,
            text="📝 Add selected to review queue",
            command=self.add_reviewed_records,
        )
        self.add_review_button.pack(side="left", padx=(0, 8))
        self.remove_selection_button = ttk.Button(
            selection_buttons,
            text="🗑️ Remove selected",
            command=self.remove_checked_records,
        )
        self.remove_selection_button.pack(side="left")

        ttk.Label(frame, text="Select a row and double-click to view all record fields:").pack(
            anchor="w", pady=(8, 0)
        )
        self.term_entry.focus_set()

    def _create_collection_tab(self, tab_title: str):
        page = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(page, text=tab_title)
        table_frame = ttk.Frame(page)
        table_frame.pack(fill="both", expand=True)
        columns = ("selected", "year", "title", "author", "url")
        table = ttk.Treeview(table_frame, columns=columns, show="headings")
        for column, title in (
            ("selected", "Select"),
            ("year", "Year"),
            ("title", "Title"),
            ("author", "Author"),
            ("url", "Article URL (click to open)"),
        ):
            if column == "selected":
                table.heading(column, text=title)
            else:
                table.heading(
                    column,
                    text=title,
                    command=lambda column=column, table=table: self.sort_collection(table, column),
                )
        table.column("selected", width=55, minwidth=55, stretch=False, anchor="center")
        table.column("year", width=75, minwidth=60, stretch=False)
        table.column("title", width=480, minwidth=220)
        table.column("author", width=260, minwidth=130)
        table.column("url", width=360, minwidth=220)
        vertical_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
        horizontal_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical_scroll.set, xscrollcommand=horizontal_scroll.set)
        table.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        count_label = ttk.Label(page, text="Double-click an article to view all fields. Total: 0 papers.")
        count_label.pack(anchor="w", pady=(8, 0))
        if tab_title == "Selected":
            self.inclusion_terms_var = tk.StringVar(value="Inclusion terms: (none)")
            ttk.Label(
                page,
                textvariable=self.inclusion_terms_var,
                wraplength=950,
                justify="left",
            ).pack(anchor="w", fill="x", pady=(8, 0))
            self.exclusion_terms_frame = ttk.Frame(page)
            self.exclusion_terms_frame.pack(fill="x", pady=(8, 0))
            filter_bar = ttk.Frame(page)
            filter_bar.pack(fill="x", pady=(8, 0))
            ttk.Label(filter_bar, text="Negative terms (comma-separated):").pack(side="left")
            self.negative_term_entry = ttk.Entry(filter_bar)
            self.negative_term_entry.pack(side="left", fill="x", expand=True, padx=8)
            self.negative_term_entry.bind("<Return>", lambda _event: self.exclude_selected_by_term())
            ttk.Button(filter_bar, text="Exclude matching papers", command=self.exclude_selected_by_term).pack(side="left")
            self.undo_selected_button = ttk.Button(filter_bar, text="Undo", command=self.undo_selected_exclusion, state="disabled")
            self.undo_selected_button.pack(side="left", padx=(8, 0))
        actions = ttk.Frame(page)
        actions.pack(anchor="e", pady=(8, 0))
        ttk.Button(
            actions,
            text="Move to Selected",
            command=lambda table=table: self.move_collection_checked(table, DEFINITIVE_PATH),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions,
            text="Move to Review",
            command=lambda table=table: self.move_collection_checked(table, REVIEW_PATH),
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions,
            text="Remove from all selections",
            command=lambda table=table: self.remove_collection_checked(table),
        ).pack(side="left")
        table.bind("<Double-1>", self.show_collection_record)
        table.bind("<Button-1>", lambda event, table=table: self.handle_collection_click(event, table))
        self.collection_records_by_table[table] = {}
        self.collection_count_labels = getattr(self, "collection_count_labels", {})
        self.collection_count_labels[table] = count_label
        self.collection_sort[table] = (None, False)
        self.collection_checked_by_table = getattr(self, "collection_checked_by_table", {})
        self.collection_checked_by_table[table] = set()
        return table

    def _create_tfidf_tab(self):
        page = ttk.Frame(self.notebook, padding=16)
        self.tfidf_page = page
        self.notebook.add(page, text="TF-IDF")
        ttk.Label(
            page,
            text=(
                "Scores each paper by cosine similarity to the TF-IDF profile of the current Selected papers. "
                "Use the ranking as a review aid, not as an automatic inclusion decision."
            ),
            wraplength=950,
            justify="left",
        ).pack(anchor="w")

        controls = ttk.Frame(page)
        controls.pack(fill="x", pady=(10, 8))
        ttk.Button(controls, text="Calculate / refresh scores", command=self.calculate_tfidf_scores).pack(side="left")
        ttk.Button(controls, text="Move to Selected", command=lambda: self.move_tfidf_record(DEFINITIVE_PATH)).pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Move to To Review", command=lambda: self.move_tfidf_record(REVIEW_PATH)).pack(side="left", padx=(8, 0))

        find_bar = ttk.Frame(page)
        find_bar.pack(fill="x", pady=(0, 8))
        ttk.Label(find_bar, text="Find in TF-IDF results:").pack(side="left")
        self.tfidf_find_entry = ttk.Entry(find_bar)
        self.tfidf_find_entry.pack(side="left", fill="x", expand=True, padx=8)
        self.tfidf_find_entry.bind("<Return>", lambda _event: self.find_next_tfidf_record())
        ttk.Button(find_bar, text="Find next", command=self.find_next_tfidf_record).pack(side="left")
        self.tfidf_status = ttk.Label(page, text="Click Calculate / refresh scores to rank the corpus.")
        self.tfidf_status.pack(anchor="w", pady=(0, 8))

        table_frame = ttk.Frame(page)
        table_frame.pack(fill="both", expand=True)
        columns = ("rank", "score", "year", "title", "status", "evidence")
        table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for column, title in (
            ("rank", "Rank"),
            ("score", "Similarity"),
            ("year", "Year"),
            ("title", "Article"),
            ("status", "Collection status"),
            ("evidence", "Top contributing terms"),
        ):
            table.heading(column, text=title)
        table.column("rank", width=55, minwidth=45, stretch=False, anchor="center")
        table.column("score", width=90, minwidth=75, stretch=False, anchor="center")
        table.column("year", width=65, minwidth=55, stretch=False, anchor="center")
        table.column("title", width=390, minwidth=180)
        table.column("status", width=115, minwidth=100, stretch=False)
        table.column("evidence", width=300, minwidth=140)
        vertical_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
        horizontal_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=vertical_scroll.set, xscrollcommand=horizontal_scroll.set)
        table.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        table.bind("<Double-1>", self.show_tfidf_record)
        table.bind("<<TreeviewSelect>>", self._show_tfidf_row_status)
        self.tfidf_records_by_iid = {}
        return table

    def _focus_tfidf_find(self, _event=None):
        if self.notebook.select() == str(self.tfidf_page):
            self.tfidf_find_entry.focus_set()
            self.tfidf_find_entry.selection_range(0, "end")
            return "break"

    def find_next_tfidf_record(self) -> None:
        query = self.tfidf_find_entry.get().strip().casefold()
        if not query:
            self.tfidf_find_entry.focus_set()
            return
        items = list(self.tfidf_table.get_children())
        if not items:
            self.tfidf_status.configure(text="Calculate TF-IDF scores before searching the results.")
            return
        selected = self.tfidf_table.selection()
        start = items.index(selected[0]) + 1 if selected and selected[0] in items else 0
        search_order = items[start:] + items[:start]
        for iid in search_order:
            record = self.tfidf_records_by_iid.get(iid, {})
            row_text = " ".join(str(value) for value in self.tfidf_table.item(iid, "values"))
            record_text = " ".join(str(value) for value in record.values() if value is not None)
            if query in f"{row_text} {record_text}".casefold():
                self.tfidf_table.selection_set(iid)
                self.tfidf_table.focus(iid)
                self.tfidf_table.see(iid)
                self.tfidf_table.focus_set()
                self._show_tfidf_row_status()
                return
        self.tfidf_status.configure(text=f'No TF-IDF result matched "{self.tfidf_find_entry.get().strip()}".')

    def _show_tfidf_row_status(self, _event=None) -> None:
        selection = self.tfidf_table.selection()
        if not selection:
            return
        iid = selection[0]
        rank, score = self.tfidf_table.set(iid, "rank"), self.tfidf_table.set(iid, "score")
        record = self.tfidf_records_by_iid.get(iid, {})
        title = record.get("title") or "Untitled"
        self.tfidf_status.configure(text=f"Rank {rank} · Similarity {score} · {title}")

    @staticmethod
    def _tfidf_tokens(record: dict) -> list[str]:
        text = " ".join(str(record.get(field) or "") for field in ("title", "abstract", "keywords"))
        words = re.findall(r"[^\W_]+(?:[-'][^\W_]+)*", text.casefold(), flags=re.UNICODE)
        stop_words = {
            "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "from", "in",
            "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this", "to",
            "using", "was", "were", "with", "we", "our", "they", "these", "those", "which",
        }
        terms = [word for word in words if word not in stop_words and len(word) > 1]
        terms.extend(
            f"{left} {right}"
            for left, right in zip(words, words[1:])
            if left not in stop_words and right not in stop_words and len(left) > 1 and len(right) > 1
        )
        return terms

    def calculate_tfidf_scores(self) -> None:
        try:
            with (BASE_DIR / "nime_papers.json").open(encoding="utf-8") as file:
                papers = json.load(file)
            with DEFINITIVE_PATH.open(encoding="utf-8") as file:
                selected = json.load(file)
            if REVIEW_PATH.exists():
                with REVIEW_PATH.open(encoding="utf-8") as file:
                    review = json.load(file)
            else:
                review = []
            if not isinstance(papers, list) or not isinstance(selected, list) or not isinstance(review, list):
                raise ValueError("The corpus and collection files must contain lists.")
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not calculate TF-IDF", str(error))
            return

        selected_ids = {self._record_identity(record) for record in selected if isinstance(record, dict)}
        review_ids = {self._record_identity(record) for record in review if isinstance(record, dict)}
        reference_indices = [
            index for index, paper in enumerate(papers)
            if isinstance(paper, dict) and self._record_identity(paper) in selected_ids
        ]
        if not reference_indices:
            messagebox.showinfo("TF-IDF", "No papers in the corpus match the current Selected collection.")
            return

        counters = [Counter(self._tfidf_tokens(paper)) if isinstance(paper, dict) else Counter() for paper in papers]
        document_frequency = Counter(term for counter in counters for term in counter)
        total_documents = max(len(papers), 1)
        idf = {
            term: math.log((total_documents + 1) / (frequency + 1)) + 1
            for term, frequency in document_frequency.items()
        }
        vectors = []
        for counter in counters:
            weights = {
                term: (1 + math.log(count)) * idf[term]
                for term, count in counter.items()
            }
            norm = math.sqrt(sum(weight * weight for weight in weights.values()))
            vectors.append({term: weight / norm for term, weight in weights.items()} if norm else {})

        centroid = Counter()
        for index in reference_indices:
            centroid.update(vectors[index])
        reference_count = len(reference_indices)
        centroid = {term: weight / reference_count for term, weight in centroid.items()}
        centroid_norm = math.sqrt(sum(weight * weight for weight in centroid.values()))
        if not centroid_norm:
            messagebox.showinfo("TF-IDF", "The selected papers do not contain enough title, abstract, or keyword text to score.")
            return
        centroid = {term: weight / centroid_norm for term, weight in centroid.items()}

        scored = []
        for index, paper in enumerate(papers):
            if not isinstance(paper, dict):
                continue
            vector = vectors[index]
            contributions = sorted(
                ((term, weight * centroid.get(term, 0.0)) for term, weight in vector.items()),
                key=lambda item: item[1],
                reverse=True,
            )
            score = sum(value for _term, value in contributions)
            identity = self._record_identity(paper)
            status = "⭐ Selected" if identity in selected_ids else "📝 To Review" if identity in review_ids else "—"
            evidence = ", ".join(term for term, value in contributions[:4] if value > 0)
            scored.append((score, paper, status, evidence))

        scored.sort(key=lambda item: item[0], reverse=True)
        self.tfidf_table.delete(*self.tfidf_table.get_children())
        self.tfidf_records_by_iid.clear()
        for rank, (score, paper, status, evidence) in enumerate(scored, start=1):
            iid = self.tfidf_table.insert(
                "", "end",
                values=(rank, f"{score:.4f}", paper.get("year", ""), paper.get("title", ""), status, evidence),
            )
            self.tfidf_records_by_iid[iid] = paper
        self.tfidf_status.configure(
            text=f"Ranked {len(scored)} papers using {reference_count} Selected paper(s) as positive examples. Scores range from 0 to 1."
        )

    def show_tfidf_record(self, _event=None) -> None:
        selection = self.tfidf_table.selection()
        if selection:
            record = self.tfidf_records_by_iid.get(selection[0])
            if record:
                self._show_record_details(record)

    def move_tfidf_record(self, destination: Path) -> None:
        selection = self.tfidf_table.selection()
        if not selection:
            messagebox.showinfo("Move paper", "Select a paper in the TF-IDF table first.")
            return
        record = self.tfidf_records_by_iid.get(selection[0])
        if not record:
            return
        current_status = self.tfidf_table.set(selection[0], "status")
        destination_status = "Selected" if destination == DEFINITIVE_PATH else "To Review"
        current_collection = "Selected" if current_status == "⭐ Selected" else "To Review" if current_status == "📝 To Review" else None
        if current_collection == destination_status:
            messagebox.showinfo("Move paper", f"This paper is already in {destination_status}.")
            return
        source_path = DEFINITIVE_PATH if current_collection == "Selected" else REVIEW_PATH if current_collection == "To Review" else None
        if source_path and source_path.exists():
            try:
                with source_path.open(encoding="utf-8") as file:
                    saved_records = json.load(file)
                identity = self._record_identity(record)
                record = next(
                    (saved for saved in saved_records if isinstance(saved, dict) and self._record_identity(saved) == identity),
                    record,
                )
            except (OSError, json.JSONDecodeError):
                pass
        if self._move_or_remove_records([record], destination, add_search_keyword=False):
            destination_name = "Selected" if destination == DEFINITIVE_PATH else "To Review"
            self.tfidf_status.configure(text=f"Moved '{record.get('title', 'paper')}' to {destination_name}.")
            self.calculate_tfidf_scores()

    def sort_collection(self, table, column: str) -> None:
        previous_column, descending = self.collection_sort[table]
        descending = not descending if previous_column == column else False
        self.collection_sort[table] = (column, descending)
        self._apply_collection_sort(table)

    def _apply_collection_sort(self, table) -> None:
        column, descending = self.collection_sort[table]
        if column is None:
            return
        labels = {
            "year": "Year",
            "title": "Title",
            "author": "Author",
            "url": "Article URL (click to open)",
        }
        for name, label in labels.items():
            arrow = (" ▼" if descending else " ▲") if name == column else ""
            table.heading(name, text=label + arrow)

        items = list(table.get_children())
        def sort_key(iid):
            value = str(table.set(iid, column) or "").strip().casefold()
            if column == "year":
                try:
                    return (0, int(value))
                except ValueError:
                    pass
            return (1, value)

        for index, iid in enumerate(sorted(items, key=sort_key, reverse=descending)):
            table.move(iid, "", index)

    def _on_tab_changed(self, _event=None) -> None:
        if hasattr(self, "collection_records_by_table"):
            self.refresh_collection_tabs()

    def refresh_collection_tabs(self) -> None:
        for table, path in (
            (self.selected_table, DEFINITIVE_PATH),
            (self.review_table, REVIEW_PATH),
        ):
            table.delete(*table.get_children())
            self.collection_records_by_table[table] = {}
            self.collection_checked_by_table[table].clear()
            try:
                if path.exists():
                    with path.open(encoding="utf-8") as file:
                        records = json.load(file)
                    if not isinstance(records, list):
                        raise ValueError(f"The JSON file must contain a list: {path}")
                else:
                    records = []
            except (OSError, json.JSONDecodeError, ValueError) as error:
                messagebox.showerror("Could not load collection", str(error))
                continue
            for record in records:
                if not isinstance(record, dict):
                    continue
                iid = table.insert(
                    "", "end", values=(UNCHECKED,
                        record.get("year", ""), record.get("title", ""),
                        record.get("author", ""), self._record_url(record),
                    )
                )
                self.collection_records_by_table[table][iid] = record
            count = len(self.collection_records_by_table[table])
            self.collection_count_labels[table].configure(
                text=f"Double-click an article to view all fields. Total: {count} papers."
            )
            if table is self.selected_table:
                inclusion_terms = []
                seen_terms = set()
                for record in self.collection_records_by_table[table].values():
                    term = str(record.get("search_keyword") or "").strip()
                    normalized = term.casefold()
                    if term and normalized not in seen_terms:
                        inclusion_terms.append(term)
                        seen_terms.add(normalized)
                display_terms = ", ".join(inclusion_terms) if inclusion_terms else "(none)"
                self.inclusion_terms_var.set(f"Inclusion terms: {display_terms}")
                self._refresh_exclusion_terms()
            self._apply_collection_sort(table)

    def _load_exclusion_terms(self) -> list[str]:
        if not EXCLUSION_TERMS_PATH.exists():
            return []
        with EXCLUSION_TERMS_PATH.open(encoding="utf-8") as file:
            terms = json.load(file)
        if not isinstance(terms, list) or not all(isinstance(term, str) for term in terms):
            raise ValueError(f"The exclusion terms file must contain a list of strings: {EXCLUSION_TERMS_PATH}")
        return terms

    def _save_exclusion_terms(self, terms: list[str]) -> None:
        EXCLUSION_TERMS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with EXCLUSION_TERMS_PATH.open("w", encoding="utf-8") as file:
            json.dump(terms, file, ensure_ascii=False, indent=2)
            file.write("\n")

    def _load_excluded_records(self) -> list[dict]:
        if not EXCLUDED_RECORDS_PATH.exists():
            return []
        with EXCLUDED_RECORDS_PATH.open(encoding="utf-8") as file:
            excluded = json.load(file)
        if not isinstance(excluded, list):
            raise ValueError(f"The excluded papers file must contain a list: {EXCLUDED_RECORDS_PATH}")
        return excluded

    def _save_excluded_records(self, excluded: list[dict]) -> None:
        EXCLUDED_RECORDS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with EXCLUDED_RECORDS_PATH.open("w", encoding="utf-8") as file:
            json.dump(excluded, file, ensure_ascii=False, indent=2)
            file.write("\n")

    def _push_selection_undo(self, records: list, terms: list[str], excluded: list[dict]) -> None:
        snapshot = json.loads(json.dumps({"records": records, "terms": terms, "excluded": excluded}))
        self.selected_undo_stack.append(snapshot)

    def _refresh_exclusion_terms(self) -> None:
        for child in self.exclusion_terms_frame.winfo_children():
            child.destroy()
        try:
            terms = self._load_exclusion_terms()
        except (OSError, json.JSONDecodeError, ValueError) as error:
            ttk.Label(self.exclusion_terms_frame, text=f"Could not load exclusion terms: {error}").pack(anchor="w")
            return
        ttk.Label(self.exclusion_terms_frame, text="Exclusion terms:").pack(side="left", anchor="n")
        if not terms:
            ttk.Label(self.exclusion_terms_frame, text="(none)").pack(side="left", padx=(6, 0))
            return
        for term in terms:
            chip = ttk.Frame(self.exclusion_terms_frame)
            chip.pack(side="left", padx=(6, 0))
            ttk.Label(chip, text=term).pack(side="left")
            tk.Button(
                chip,
                text="×",
                command=lambda term=term: self.remove_exclusion_term(term),
                relief="flat",
                borderwidth=0,
                padx=5,
                pady=0,
                cursor="hand2",
                takefocus=True,
            ).pack(side="left")

    def _show_exclusion_results(self, removed_matches: list[tuple[dict, list[str]]]) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Excluded papers")
        dialog.geometry("820x440")
        dialog.minsize(580, 300)
        dialog.transient(self)

        ttk.Label(
            dialog,
            text=f"Excluded {len(removed_matches)} paper(s). Matching exclusion terms are listed below:",
            padding=(12, 12, 12, 8),
        ).pack(anchor="w")

        frame = ttk.Frame(dialog, padding=(12, 0, 12, 8))
        frame.pack(fill="both", expand=True)
        columns = ("year", "title", "terms")
        table = ttk.Treeview(frame, columns=columns, show="headings")
        table.heading("year", text="Year")
        table.heading("title", text="Article")
        table.heading("terms", text="Matching exclusion term(s)")
        table.column("year", width=70, minwidth=55, stretch=False, anchor="center")
        table.column("title", width=400, minwidth=180)
        table.column("terms", width=280, minwidth=140)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        table.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        for record, matched_terms in removed_matches:
            table.insert(
                "",
                "end",
                values=(record.get("year", ""), record.get("title", "Untitled"), ", ".join(matched_terms)),
            )

        ttk.Button(dialog, text="Close", command=dialog.destroy).pack(anchor="e", padx=12, pady=(0, 12))
        dialog.grab_set()

    def remove_exclusion_term(self, term: str) -> None:
        try:
            with DEFINITIVE_PATH.open(encoding="utf-8") as file:
                records = json.load(file)
            if not isinstance(records, list):
                raise ValueError(f"The JSON file must contain a list: {DEFINITIVE_PATH}")
            terms = self._load_exclusion_terms()
            excluded = self._load_excluded_records()
            active_terms = [saved for saved in terms if saved.casefold() != term.casefold()]
            if len(active_terms) == len(terms):
                self._refresh_exclusion_terms()
                return
            self._push_selection_undo(records, terms, excluded)
            selected_ids = {self._record_identity(record) for record in records if isinstance(record, dict)}
            restored = []
            remaining_excluded = []
            for entry in excluded:
                if not isinstance(entry, dict) or not isinstance(entry.get("record"), dict):
                    continue
                excluded_by = entry.get("excluded_by", [])
                if not isinstance(excluded_by, list):
                    excluded_by = []
                excluded_by = [saved for saved in excluded_by if saved.casefold() != term.casefold()]
                if excluded_by:
                    entry["excluded_by"] = excluded_by
                    remaining_excluded.append(entry)
                else:
                    record = entry["record"]
                    identity = self._record_identity(record)
                    if identity not in selected_ids:
                        records.append(record)
                        selected_ids.add(identity)
                        restored.append(record)
            with DEFINITIVE_PATH.open("w", encoding="utf-8") as file:
                json.dump(records, file, ensure_ascii=False, indent=2)
                file.write("\n")
            self._save_exclusion_terms(active_terms)
            self._save_excluded_records(remaining_excluded)
            self._refresh_exclusion_terms()
            self.refresh_collection_tabs()
            self.undo_selected_button.configure(state="normal")
            if restored:
                messagebox.showinfo("Restore papers", f"Restored {len(restored)} paper(s) after removing '{term}'.")
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not remove exclusion term", str(error))

    def exclude_selected_by_term(self) -> None:
        terms = [term.strip() for term in self.negative_term_entry.get().split(",") if term.strip()]
        if not terms:
            messagebox.showinfo("Exclude papers", "Enter a negative term.")
            return
        try:
            with DEFINITIVE_PATH.open(encoding="utf-8") as file:
                records = json.load(file)
            if not isinstance(records, list):
                raise ValueError(f"The JSON file must contain a list: {DEFINITIVE_PATH}")
            saved_terms = self._load_exclusion_terms()
            excluded = self._load_excluded_records()
            saved_term_keys = {term.casefold() for term in saved_terms}
            for term in terms:
                if term.casefold() not in saved_term_keys:
                    saved_terms.append(term)
                    saved_term_keys.add(term.casefold())
            match_terms = [term.casefold() for term in terms]
            def matching_terms(record):
                if not isinstance(record, dict):
                    return []
                searchable = " ".join(str(value) for value in record.values() if value is not None).casefold()
                return [original for original, normalized in zip(terms, match_terms) if normalized in searchable]
            removed_matches = [(record, matching_terms(record)) for record in records]
            removed_matches = [(record, hits) for record, hits in removed_matches if hits]
            archived_by_id = {
                self._record_identity(entry["record"]): entry
                for entry in excluded
                if isinstance(entry, dict) and isinstance(entry.get("record"), dict)
            }
            for record, hits in removed_matches:
                identity = self._record_identity(record)
                entry = archived_by_id.get(identity)
                if entry is None:
                    entry = {"record": record, "excluded_by": []}
                    excluded.append(entry)
                    archived_by_id[identity] = entry
                existing = {saved.casefold() for saved in entry.get("excluded_by", []) if isinstance(saved, str)}
                entry["excluded_by"] = list(entry.get("excluded_by", [])) + [hit for hit in hits if hit.casefold() not in existing]
            # Previously excluded records may also match this newly applied term.
            for entry in excluded:
                record = entry.get("record") if isinstance(entry, dict) else None
                if not isinstance(record, dict):
                    continue
                hits = matching_terms(record)
                existing = {saved.casefold() for saved in entry.get("excluded_by", []) if isinstance(saved, str)}
                entry["excluded_by"] = list(entry.get("excluded_by", [])) + [hit for hit in hits if hit.casefold() not in existing]
            if not removed_matches:
                self._save_exclusion_terms(saved_terms)
                self._save_excluded_records(excluded)
                self._refresh_exclusion_terms()
                messagebox.showinfo("Exclude papers", "No selected papers contain any of these terms.")
                return
            self._push_selection_undo(records, self._load_exclusion_terms(), self._load_excluded_records())
            removed_ids = {id(record) for record, _hits in removed_matches}
            remaining = [record for record in records if id(record) not in removed_ids]
            with DEFINITIVE_PATH.open("w", encoding="utf-8") as file:
                json.dump(remaining, file, ensure_ascii=False, indent=2)
                file.write("\n")
            self._save_exclusion_terms(saved_terms)
            self._save_excluded_records(excluded)
            self.refresh_collection_tabs()
            self.undo_selected_button.configure(state="normal")
            self._show_exclusion_results(removed_matches)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not exclude papers", str(error))

    def undo_selected_exclusion(self) -> None:
        if not self.selected_undo_stack:
            return
        previous = self.selected_undo_stack.pop()
        try:
            if isinstance(previous, dict):
                records = previous["records"]
                terms = previous["terms"]
                excluded = previous["excluded"]
            else:
                records = previous
                terms = self._load_exclusion_terms()
                excluded = self._load_excluded_records()
            with DEFINITIVE_PATH.open("w", encoding="utf-8") as file:
                json.dump(records, file, ensure_ascii=False, indent=2)
                file.write("\n")
            self._save_exclusion_terms(terms)
            self._save_excluded_records(excluded)
            self.refresh_collection_tabs()
            if not self.selected_undo_stack:
                self.undo_selected_button.configure(state="disabled")
        except OSError as error:
            self.selected_undo_stack.append(previous)
            messagebox.showerror("Could not undo exclusion", str(error))

    def show_collection_record(self, event=None) -> None:
        table = event.widget if event else None
        if table is None:
            return
        selection = table.selection()
        if not selection:
            return
        record = self.collection_records_by_table.get(table, {}).get(selection[0])
        if record is not None:
            self._show_record_details(record)

    def handle_collection_click(self, event, table) -> None:
        if table.identify_region(event.x, event.y) != "cell":
            return
        iid = table.identify_row(event.y)
        column = table.identify_column(event.x)
        if iid and column == "#1":
            values = list(table.item(iid, "values"))
            values[0] = UNCHECKED if values[0] == CHECKED else CHECKED
            table.item(iid, values=values)
            return "break"
        if iid and column == "#5":
            record = self.collection_records_by_table.get(table, {}).get(iid)
            url = self._record_url(record) if record else ""
            if url:
                self.open_article_url(url)
            return "break"

    def _checked_collection_records(self, table) -> list:
        records = self.collection_records_by_table.get(table, {})
        return [
            records[iid]
            for iid in table.get_children()
            if table.item(iid, "values")[0] == CHECKED and iid in records
        ]

    def move_collection_checked(self, table, destination: Path) -> None:
        records = self._checked_collection_records(table)
        if not records:
            messagebox.showinfo("Move papers", "Select at least one paper.")
            return
        destination_name = "Selected" if destination == DEFINITIVE_PATH else "Review"
        if self._move_or_remove_records(records, destination):
            messagebox.showinfo("Move papers", f"Moved {len(records)} paper(s) to {destination_name}.")

    def remove_collection_checked(self, table) -> None:
        records = self._checked_collection_records(table)
        if not records:
            messagebox.showinfo("Remove papers", "Select at least one paper.")
            return
        if self._move_or_remove_records(records, None):
            messagebox.showinfo("Remove papers", f"Removed {len(records)} paper(s) from all selections.")

    def _move_or_remove_records(
        self,
        records: list,
        destination: Path | None,
        add_search_keyword: bool = True,
    ) -> bool:
        selected_ids = {self._record_identity(record) for record in records}
        collections = {}
        try:
            for path in (DEFINITIVE_PATH, REVIEW_PATH):
                if path.exists():
                    with path.open(encoding="utf-8") as file:
                        current = json.load(file)
                    if not isinstance(current, list):
                        raise ValueError(f"The JSON file must contain a list: {path}")
                else:
                    current = []
                collections[path] = [
                    item for item in current
                    if not isinstance(item, dict)
                    or self._record_identity(item) not in selected_ids
                ]

            if destination is not None:
                destination_items = collections[destination]
                present_ids = {
                    self._record_identity(item)
                    for item in destination_items
                    if isinstance(item, dict)
                }
                for record in records:
                    identity = self._record_identity(record)
                    if identity not in present_ids:
                        saved_record = dict(record)
                        if add_search_keyword and destination == DEFINITIVE_PATH and self.term_entry.get().strip():
                            saved_record.setdefault("search_keyword", self.term_entry.get().strip())
                        destination_items.append(saved_record)
                        present_ids.add(identity)

            for path, items in collections.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8") as file:
                    json.dump(items, file, ensure_ascii=False, indent=2)
                    file.write("\n")
            self.refresh_collection_tabs()
            if self.results_table.get_children():
                self.populate_results([
                    self.records_by_iid[iid] for iid in self.results_table.get_children()
                ])
            return True
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not update collections", str(error))
            return False

    def show_selected_record(self, _event=None) -> None:
        selection = self.results_table.selection()
        if not selection:
            return
        record = getattr(self, "records_by_iid", {}).get(selection[0])
        if record is None:
            return

        self._show_record_details(record)

    def _show_record_details(self, record: dict) -> None:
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

    def handle_table_click(self, event) -> None:
        if self.results_table.identify_region(event.x, event.y) != "cell":
            return
        iid = self.results_table.identify_row(event.y)
        column = self.results_table.identify_column(event.x)
        if iid and column == "#1":
            values = list(self.results_table.item(iid, "values"))
            values[0] = UNCHECKED if values[0] == CHECKED else CHECKED
            self.results_table.item(iid, values=values)
            return "break"
        if iid and column == "#6":
            record = self.records_by_iid.get(iid)
            url = self._record_url(record) if record else ""
            if url:
                self.open_article_url(url)
            return "break"

    @staticmethod
    def _record_url(record: dict) -> str:
        url = str(record.get("url") or "").strip()
        if url:
            return url
        doi = str(record.get("doi") or "").strip()
        if doi:
            return f"https://doi.org/{doi.removeprefix('https://doi.org/').removeprefix('http://doi.org/')}"
        return ""

    @staticmethod
    def open_article_url(url: str) -> None:
        chrome = next(
            (
                shutil.which(name)
                for name in ("google-chrome", "google-chrome-stable", "chrome")
                if shutil.which(name)
            ),
            None,
        )
        try:
            if chrome:
                subprocess.Popen([chrome, url])
            else:
                webbrowser.open(url)
        except OSError as error:
            messagebox.showerror("Could not open article", str(error))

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
        self._add_checked_records_to(DEFINITIVE_PATH, "Definitive selection")

    def add_reviewed_records(self) -> None:
        self._add_checked_records_to(REVIEW_PATH, "Review queue")

    def remove_checked_records(self) -> None:
        selected = self._checked_records()
        if not selected:
            messagebox.showinfo("Remove selected", "Select at least one paper.")
            return

        selected_ids = {self._record_identity(record) for record in selected}
        current_records = [
            self.records_by_iid[iid] for iid in self.results_table.get_children()
        ]
        try:
            removed = 0
            for saved_path in (DEFINITIVE_PATH, REVIEW_PATH):
                if not saved_path.exists():
                    continue
                with saved_path.open(encoding="utf-8") as file:
                    saved_records = json.load(file)
                if not isinstance(saved_records, list):
                    raise ValueError(f"The JSON file must contain a list: {saved_path}")
                remaining = []
                for record in saved_records:
                    if isinstance(record, dict) and self._record_identity(record) in selected_ids:
                        removed += 1
                    else:
                        remaining.append(record)
                with saved_path.open("w", encoding="utf-8") as file:
                    json.dump(remaining, file, ensure_ascii=False, indent=2)
                    file.write("\n")

            # Applying an action clears the checkboxes so the next action starts
            # with no stale selection.
            self.populate_results(current_records)
            self.refresh_collection_tabs()
            self.status.configure(text=f"Removed {removed} saved paper entry/entries.")
            messagebox.showinfo("Remove selected", f"Removed {removed} saved paper entry/entries.")
        except (OSError, json.JSONDecodeError, ValueError) as error:
            messagebox.showerror("Could not remove papers", str(error))

    def _checked_records(self) -> list:
        return [
            self.records_by_iid[iid]
            for iid in self.results_table.get_children()
            if self.results_table.item(iid, "values")[0] == CHECKED
            and iid in self.records_by_iid
        ]

    def _add_checked_records_to(self, destination: Path, destination_name: str) -> None:
        selected = self._checked_records()
        if not selected:
            messagebox.showinfo(destination_name, "Select at least one paper.")
            return

        try:
            collections = {}
            for path, name in (
                (DEFINITIVE_PATH, "Definitive selection"),
                (REVIEW_PATH, "Review queue"),
            ):
                if path.exists():
                    with path.open(encoding="utf-8") as file:
                        records = json.load(file)
                    if not isinstance(records, list):
                        raise ValueError(f"The JSON file for {name} must contain a list.")
                else:
                    records = []
                collections[path] = records

            selected_ids = {self._record_identity(record) for record in selected}
            other_destination = REVIEW_PATH if destination == DEFINITIVE_PATH else DEFINITIVE_PATH
            collections[other_destination] = [
                record
                for record in collections[other_destination]
                if not isinstance(record, dict)
                or self._record_identity(record) not in selected_ids
            ]

            destination_records = collections[destination]
            identities = {
                self._record_identity(record)
                for record in destination_records
                if isinstance(record, dict)
            }
            added = 0
            search_keyword = self.term_entry.get().strip()
            for record in selected:
                identity = self._record_identity(record)
                if identity not in identities:
                    saved_record = dict(record)
                    if destination == DEFINITIVE_PATH:
                        saved_record["search_keyword"] = search_keyword
                    destination_records.append(saved_record)
                    identities.add(identity)
                    added += 1

            for path, records in collections.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8") as file:
                    json.dump(records, file, ensure_ascii=False, indent=2)
                    file.write("\n")

            current_records = [
                self.records_by_iid[iid] for iid in self.results_table.get_children()
            ]
            self.populate_results(current_records)
            self.refresh_collection_tabs()
            self.status.configure(text=f"Added {added} paper(s) to {destination_name.lower()}.")
            messagebox.showinfo(
                destination_name,
                f"Added {added} paper(s). Total: {len(destination_records)}.\n{destination}",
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
                output_path = BASE_DIR / "output" / f"results_{self._filename_term(term)}.json"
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
        return (filename_term[:80] or "empty")

    def populate_results(self, records: list, selected_ids: set | None = None) -> None:
        self.results_table.delete(*self.results_table.get_children())
        self.records_by_iid = {}
        selected_ids = selected_ids or set()
        definitive_ids = set()
        review_ids = set()
        try:
            for saved_path, destination_ids in (
                (DEFINITIVE_PATH, definitive_ids),
                (REVIEW_PATH, review_ids),
            ):
                if not saved_path.exists():
                    continue
                with saved_path.open(encoding="utf-8") as file:
                    saved_records = json.load(file)
                if isinstance(saved_records, list):
                    destination_ids.update(
                        self._record_identity(record)
                        for record in saved_records
                        if isinstance(record, dict)
                    )
        except (OSError, json.JSONDecodeError):
            pass
        for record in records:
            if not isinstance(record, dict):
                continue
            identity = self._record_identity(record)
            in_definitive = identity in definitive_ids
            in_review = identity in review_ids
            if in_definitive and in_review:
                saved_status = "⭐ Definitive + 📝 Review"
            elif in_definitive:
                saved_status = "⭐ Definitive"
            elif in_review:
                saved_status = "📝 Review"
            else:
                saved_status = ""
            iid = self.results_table.insert(
                "",
                "end",
                values=(
                    CHECKED if identity in selected_ids else UNCHECKED,
                    saved_status,
                    record.get("year", ""),
                    record.get("title", ""),
                    record.get("author", ""),
                    self._record_url(record),
                ),
            )
            self.records_by_iid[iid] = record


if __name__ == "__main__":
    SearchApp().mainloop()
