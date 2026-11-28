import lancedb
db = lancedb.connect(r"C:\Users\user\local_indexer\indexer\vector_db")
print("Tables:", db.list_tables())
if "chunks" in db.list_tables():
    t = db.open_table("chunks")
    print("Vector rows:", t.count_rows())
