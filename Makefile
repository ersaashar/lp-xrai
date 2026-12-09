# run backend on dev env
bdev: build-web          
	cd backend && uv run uvicorn app.main:app \
		--host 127.0.0.1 \
		--port 18000 \
		--reload \
		--reload-dir app \
		--reload-dir ../frontend/dist

# run frontend on dev env
fdev:
	cd frontend && npm run dev

# build distributed backend
# We use --collect-all for AI libs to ensure metadata, YAML configs, and DLLs are included.
# build distributed backend
# build distributed backend using PyInstaller
build-backend-pyi:
	cd backend && \
	uv run pyinstaller --noconfirm --onedir --console \
		--name run_server \
		--add-data "models;models" \
		--add-data "bin;bin" \
		--add-data ".venv/Lib/site-packages/ultralytics/cfg;ultralytics/cfg" \
		--collect-all ultralytics \
		--collect-all openvino \
		--collect-all lap \
		--collect-submodules cv2 \
		--hidden-import uvicorn.logging \
		--hidden-import uvicorn.loops.asyncio \
		--hidden-import uvicorn.protocols.http.httptools_impl \
		--hidden-import uvicorn.protocols.websockets.websockets_impl \
		--hidden-import uvicorn.lifespan.on \
		run_server.py && \
	uv run python -c "import shutil, os; s='../frontend/dist'; d='dist/run_server/dist'; shutil.copytree(s, d, dirs_exist_ok=True) if os.path.exists(s) else print('Web dist not found')"

# build building windows(or multiplatform) app, including backend services inside
build-frontend:
	cd frontend && npm run build

build-web:
	cd frontend && npm run build:web

# prebuilt web UI shipped in script/web-dist.zip for client source runs
build-dist-zip:
	cd frontend && npm run build:web && \
	uv run --no-project python -c "import shutil; shutil.make_archive('../script/web-dist','zip','.','dist')"

build-all:
	make build-web && make build-backend-pyi && make build-frontend

pre-commit: 
	uvx pre-commit run --all-files
