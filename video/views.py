from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect, render

from core.models import House

from .models import Camera
from .vhs import VhsError, fetch_streams, import_streams, security_url


@staff_member_required
def desk_cameras(request):
    if request.method == "POST" and request.POST.get("action") == "import":
        try:
            streams = fetch_streams()
        except VhsError as exc:
            messages.error(request, str(exc))
        else:
            created = import_streams(streams)
            messages.success(request, f"Импортировано камер: {created}.")
        return redirect("desk_cameras")

    error = None
    try:
        streams = fetch_streams()
    except VhsError as exc:
        streams = []
        error = str(exc)

    live = {stream.get("path"): stream for stream in streams}
    cameras = Camera.objects.filter(is_active=True).order_by("sort_order", "name")
    rows = [{"camera": camera, "stream": live.get(camera.stream_path)} for camera in cameras]
    known_paths = {camera.stream_path for camera in cameras}

    return render(
        request,
        "video/desk_cameras.html",
        {
            "rows": rows,
            "error": error,
            "unmatched": [stream for stream in streams if stream.get("path") not in known_paths],
            "online": sum(1 for row in rows if row["stream"]),
            "total": len(rows),
            "streams_available": len(streams),
            "security_url": security_url(),
            "house": House.objects.first(),
        },
    )
