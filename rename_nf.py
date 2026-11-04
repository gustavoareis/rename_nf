import re, csv, sys, argparse
from pathlib import Path

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

# Ajuste se o Tesseract estiver em outro lugar
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

NOME_PASTA = "scans_nf"   # troque pelo nome que quiser
PASTA_PADRAO = Path(__file__).resolve().parent / NOME_PASTA

LOG = "renomeacao_log.csv"


def ocr_primeira_pagina(pdf: Path, dpi=300) -> str:
    with fitz.open(pdf) as doc:
        pix = doc[0].get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    try:
        return pytesseract.image_to_string(img, lang="por")
    except pytesseract.TesseractError:
        return pytesseract.image_to_string(img)  # sem pacote 'por'


def numero_da_nf(texto: str):
    """Retorna o número da NF (str) ou None. Suporta NFS-e e DANFE."""
    # 1) NFS-e municipal: "NÚMERO DA NFS-E  738"
    m = re.search(r"N[ÚU]MERO\s+DA\s+NFS?-?E\s*[:\-]?\s*(\d{1,9})", texto, re.I)
    if m:
        return str(int(m.group(1)))

    # 2) DANFE: chave de acesso de 44 dígitos -> nNF = posições 26 a 34
    so_digitos = re.sub(r"[^\d]", "", texto)
    for chave in re.finditer(r"(?=(\d{44}))", so_digitos):
        c = chave.group(1)
        if c[20:22] == "55":  # modelo 55 = NF-e
            return str(int(c[25:34]))

    # 3) DANFE: "Nº 92 ... SÉRIE"
    m = re.search(r"N[ºo°]\.?\s*0*(\d{1,9})\s*S[ÉE]RIE", texto, re.I)
    if m:
        return m.group(1)
    return None


def numero_do_recibo(texto: str):
    m = re.search(r"NF\s*N[ºo°]?\.?\s*0*(\d{1,9})", texto, re.I)
    return m.group(1) if m else None


def chave_ordem(p: Path):
    # scan.pdf é o primeiro; os demais ordenam pelo timestamp no nome
    return (0, "") if p.stem.lower() == "scan" else (1, p.name)


def destino_livre(pasta: Path, nome: str) -> Path:
    alvo = pasta / f"{nome}.pdf"
    i = 2
    while alvo.exists():
        alvo = pasta / f"{nome} ({i}).pdf"
        i += 1
    return alvo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pasta", nargs="?", default=str(PASTA_PADRAO))
    ap.add_argument("--apply", action="store_true", help="renomeia de verdade (padrão: simulação)")
    ap.add_argument("--undo", action="store_true", help="desfaz usando o log")
    args = ap.parse_args()
    pasta = Path(args.pasta)
    pasta.mkdir(parents=True, exist_ok=True)

    if args.undo:
        with open(pasta / LOG, encoding="utf-8") as f:
            for novo, antigo in reversed([(r[1], r[0]) for r in csv.reader(f, delimiter=";")][1:]):
                if (pasta / novo).exists():
                    (pasta / novo).rename(pasta / antigo)
                    print(f"{novo} -> {antigo}")
        return

    arquivos = sorted((p for p in pasta.glob("scan*.pdf")), key=chave_ordem)
    print(f"{len(arquivos)} arquivos encontrados.")
    if len(arquivos) % 3:
        print("ATENÇÃO: quantidade não é múltiplo de 3, a sequência pode estar desalinhada!")

    plano, revisar = [], []
    for i in range(0, len(arquivos) - len(arquivos) % 3, 3):
        nf, prop, rec = arquivos[i:i + 3]
        n_nf = numero_da_nf(ocr_primeira_pagina(nf))
        n_rec = numero_do_recibo(ocr_primeira_pagina(rec, dpi=200))

        if n_nf and n_rec and n_nf != n_rec:
            revisar.append((nf.name, f"NF={n_nf} mas recibo={n_rec}"))
            continue
        numero = n_nf or n_rec
        if not numero:
            revisar.append((nf.name, "número não encontrado"))
            continue
        if not n_nf or not n_rec:
            revisar.append((nf.name, f"(renomeado, mas só uma leitura: nf={n_nf}, recibo={n_rec})"))

        plano += [(nf, f"NF {numero}"),
                  (prop, f"PROPOSTAS NF {numero}"),
                  (rec, f"RECIBO NF {numero}")]
        print(f"grupo {i//3 + 1}: NF {numero}")

    # Renomeia (com checagem de duplicado)
    log = []
    for arq, novo_nome in plano:
        alvo = destino_livre(pasta, novo_nome)
        print(f"{arq.name}  ->  {alvo.name}")
        if args.apply:
            arq.rename(alvo)
            log.append((arq.name, alvo.name))

    if args.apply and log:
        with open(pasta / LOG, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["antigo", "novo"])
            w.writerows(log)
        print(f"\nLog salvo em {pasta / LOG}")
    elif not args.apply:
        print("\n*** SIMULAÇÃO: nada foi renomeado. Use --apply para executar. ***")

    if revisar:
        print("\nPRECISAM DE REVISÃO MANUAL:")
        for nome, motivo in revisar:
            print(f"  {nome}: {motivo}")


if __name__ == "__main__":
    main()