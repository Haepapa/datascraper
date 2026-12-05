import azure.functions as func

from shared.blob_utils import save_json_to_blob


async def main(req: func.HttpRequest) -> func.HttpResponse:
    """
    Saves JSON data to the URL list blob.
    """
    try:
        data = req.get_json()
    except ValueError:
        return func.HttpResponse("Invalid JSON body", status_code=400)

    await save_json_to_blob(data, container="data", blob="urls.json")

    return func.HttpResponse("Blob overwritten successfully", status_code=200)
