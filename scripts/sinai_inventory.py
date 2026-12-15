"""Read the two Sinai projects and the three named Gospel documents in eScriptorium."""
import os, sys, json, csv, io
from pathlib import Path
from collections import Counter
from django.db import connection, transaction
from django.db.models import Count, Q
from core.models import Document, DocumentPart, Line, Block

OUT = Path(os.environ["SINAI_OUT"])
MODE = os.environ.get("SINAI_MODE", "inventory")
SCOPE = {"sinai-all-manuscripts-htr": "collection", "sinai": "samples"}
EXTRA = {45:"291", 46:"286", 47:"76"}

def record(name, text):
    dst = OUT / name
    tmp = dst.with_suffix(dst.suffix+'.tmp')
    tmp.write_bytes(text.encode('utf-8'))
    tmp.replace(dst)

def scope_docs():
    qs = Document.objects.filter(Q(project__slug__in=list(SCOPE)) |
        Q(project__slug="anthonys-gospel",pk__in=list(EXTRA))).order_by("pk")
    docs = []
    for doc, title, slug in qs.values_list("pk","name","project__slug"):
        if slug not in SCOPE and ("sinai" not in title.lower() or EXTRA[doc] not in title):
            raise ValueError(f"Check document {doc} before including it")
        docs.append(dict(doc=doc,title=title,group=SCOPE.get(slug,"gospel"),project=slug))
    if not any(d["group"]=="collection" for d in docs):
        raise RuntimeError("Sinai project not found. Check the project slugs.")
    return docs

def inventory():
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        docs = scope_docs()
        ids = [d["doc"] for d in docs]
        print("Scope",dict(Counter(d["group"] for d in docs)),flush=True)
        schema = {model.__name__:[f.attname for f in model._meta.concrete_fields]
                  for model in (Document,DocumentPart,Line,Block)}
        record("schema.json",json.dumps(schema,indent=2))
        page_counts = dict(DocumentPart.objects.filter(document_id__in=ids).values_list(
            "document_id").annotate(n=Count("pk")).order_by())
        lines = Line.objects.filter(document_part__document_id__in=ids).values_list(
            "document_part__document_id").annotate(n=Count("pk"),
            segmented=Count("document_part_id",distinct=True)).order_by()
        stats = {doc:(n,s) for doc,n,s in lines}
        for d in docs:
            d["pages"]=page_counts.get(d["doc"],0)
            d["lines"], d["segmented"]=stats.get(d["doc"],(0,0))
            d["empty"]=d["pages"]-d["segmented"]
    buf = io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=list(docs[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(docs)
    record("documents.csv",buf.getvalue())
    for group in ("collection","samples","gospel"):
        subset=[d for d in docs if d["group"]==group]
        print(group, len(subset), "documents", *(f"{sum(d[k] for d in subset):,} {k}" for k in
            ("pages","segmented","lines","empty")),flush=True)
    print("Inventory complete. Document 19 and unrelated projects excluded.",flush=True)
    return docs

def main():
    docs = inventory()
    if MODE in ("pilot","full"):
        sys.path.insert(0,os.environ["SINAI_SCRIPTS"])
        from sinai_export import export
        export(docs,OUT,MODE)

main()
