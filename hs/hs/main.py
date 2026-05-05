import os

import uvicorn


def main() -> None:
    host = os.getenv("HS_HOST", "0.0.0.0")
    port = int(os.getenv("HS_PORT", "8890"))
    uvicorn.run("hs.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
