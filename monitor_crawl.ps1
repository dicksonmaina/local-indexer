while($true) {
    echo "=== $(Get-Date -Format 'HH:mm:ss') ==="
    $prog = Select-String -LiteralPath 'C:\Users\user\local_indexer\indexing_final.log' -Pattern 'Progress:' | Select-Object -Last 1
    if ($prog) { $prog }
    $disk = Get-PSDrive -PSProvider FileSystem | Select-Object -First 1 | Select-Object @{N='FreeGB';E={[math]::Round($_.Free/1GB,2)}}
    $disk
    $count = & 'C:\Python314\python.exe' -c 'import sqlite3; c=sqlite3.connect(r\"C:\\Users\\user\\local_indexer\\indexer\\fts_index.db\"); print(c.execute(\"SELECT count(*) FROM files\").fetchone()[0]); c.close()'
    echo "DB files: $count"
    $complete = Select-String -LiteralPath 'C:\Users\user\local_indexer\indexing_final.log' -Pattern 'INDEXING COMPLETE' | Select-Object -Last 1
    if ($complete) { echo "=== CRAWL COMPLETE ==="; break }
    Start-Sleep -Seconds 60
}
