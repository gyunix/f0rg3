import uvicorn


def main() -> None:
    # reload=True restarts the server when you save a file. Dev only, obviously.
    # access_log=False: our middleware logs requests already, with the request id.
    uvicorn.run("f0rg3.api.app:app", host="127.0.0.1", port=8000, reload=True, access_log=False)
