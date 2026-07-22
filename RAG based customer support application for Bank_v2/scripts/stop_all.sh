#!/usr/bin/env bash
# scripts/stop_all.sh
if [ -f /tmp/bankrag_pids.txt ]; then
    PIDS=$(cat /tmp/bankrag_pids.txt)
    for PID in $PIDS; do
        kill "$PID" 2>/dev/null && echo "Stopped PID $PID" || true
    done
    rm /tmp/bankrag_pids.txt
    echo "All BankRAG services stopped."
else
    echo "No PID file found. Services may not be running."
fi
