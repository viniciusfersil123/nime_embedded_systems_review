#!/usr/bin/env python3
"""Search nime_papers.json for a case-insensitive term in paper records."""

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any


def contains_term(value: Any, term: str, case_sensitive: bool, exact: bool) -> bool:
    """Return whether any string nested in value matches the requested term."""
    if isinstance(value, str):
        if exact:
            # Exact means a whole word/phrase within a field, not that the entire
            # field must equal the search term. Unicode-aware \w boundaries also
            # prevent matching "owl" inside "owls".
            pattern = rf"(?<!\w){re.escape(term)}(?!\w)"
            flags = 0 if case_sensitive else re.IGNORECASE
            return re.search(pattern, value, flags=flags) is not None
        candidate = value if case_sensitive else value.casefold()
        needle = term if case_sensitive else term.casefold()
        return needle in candidate
    if isinstance(value, dict):
        return any(
            contains_term(key, term, case_sensitive, exact)
            or contains_term(item, term, case_sensitive, exact)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(contains_term(item, term, case_sensitive, exact) for item in value)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Busca uma palavra nos registros de nime_papers.json (sem diferenciar maiúsculas)."
    )
    parser.add_argument("palavra", help="Palavra ou trecho que você quer procurar")
    parser.add_argument(
        "--case-sensitive",
        action="store_true",
        help="Diferencia letras maiúsculas e minúsculas",
    )
    parser.add_argument(
        "--exact",
        action="store_true",
        help="Exige correspondência da palavra/expressão inteira dentro do campo",
    )
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent
    input_path = base_dir / "nime_papers.json"
    output_dir = base_dir / "output"

    try:
        with input_path.open(encoding="utf-8") as file:
            papers = json.load(file)
    except FileNotFoundError:
        parser.error(f"arquivo não encontrado: {input_path}")
    except json.JSONDecodeError as error:
        parser.error(f"JSON inválido em {input_path}: {error}")

    if not isinstance(papers, list):
        parser.error("o arquivo nime_papers.json deve conter uma lista de objetos")

    matches = [
        paper
        for paper in papers
        if contains_term(paper, args.palavra, args.case_sensitive, args.exact)
    ]
    output_dir.mkdir(parents=True, exist_ok=True)

    # Start each run with a clean output directory so only the latest result remains.
    for item in output_dir.iterdir():
        if item.is_dir() and not item.is_symlink():
            shutil.rmtree(item)
        else:
            item.unlink()

    # Keep the search term recognizable while ensuring it is a safe filename.
    filename_term = re.sub(r"[^\w.-]+", "_", args.palavra, flags=re.UNICODE).strip("._")
    filename_term = filename_term[:80] or "vazio"
    output_path = output_dir / f"resultados_{filename_term}.json"

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(matches, file, ensure_ascii=False, indent=2)
        file.write("\n")

    print(f"{len(matches)} registro(s) encontrado(s). Resultado: {output_path}")


if __name__ == "__main__":
    main()
