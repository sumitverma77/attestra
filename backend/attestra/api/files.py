"""File downloads."""
from fastapi.responses import Response

TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def office(data: bytes, filename: str) -> Response:
    """A Word or Excel file to download."""
    return Response(data, media_type=TYPES[filename.rsplit(".", 1)[1]], headers={"Content-Disposition": f'attachment; filename="{filename}"'})
