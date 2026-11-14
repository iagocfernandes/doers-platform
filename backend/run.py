"""Run from project root: python3 -m backend.run. Never binds to the public network."""
import os
import uvicorn

if __name__ == '__main__':
    uvicorn.run('backend.app:app', host='127.0.0.1', port=int(os.environ.get('DOERS_PANEL_PORT', '4187')),
                access_log=False)
