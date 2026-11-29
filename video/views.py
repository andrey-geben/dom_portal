from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.models import House

from .models import Camera
from .vhs import VhsError, cameras_for, fetch_streams, import_streams, security_available, security_url


@staff_member_required
def desk_cameras(request):
    house = House.objects.first()

    if request.method == "POST" and request.POST.get("action") == "import":
        try:
            streams = fetch_streams(house=house)
        except VhsError as exc:
            messages.error(request, str(exc))
        else:
            created = import_streams(streams)
            messages.success(request, f"Импортировано камер: {created}.")
        return redirect("desk_cameras")

    error = None
    try:
        streams = fetch_streams(house=house)
    except VhsError as exc:
        streams = []
        error = str(exc)

    live = {stream.get("path"): stream for stream in streams}
    cameras = Camera.objects.filter(is_active=True).order_by("sort_order", "name")
    rows = []
    for camera in cameras:
        stream = live.get(camera.stream_path) if camera.stream_type == Camera.StreamType.VHS else None
        rows.append(
            {
                "camera": camera,
                "stream": stream,
                "direct_url": camera.source_url if camera.is_direct else "",
            }
        )
    known_paths = {camera.stream_path for camera in cameras}

    return render(
        request,
        "video/desk_cameras.html",
        {
            "rows": rows,
            "error": error,
            "unmatched": [stream for stream in streams if stream.get("path") not in known_paths],
            "online": sum(1 for row in rows if row["stream"] or row["direct_url"]),
            "total": len(rows),
            "streams_available": len(streams),
            "security_url": security_url(house),
            "security_ready": security_available(house=house),
            "house": house,
        },
    )


@login_required
def my_cameras(request):
    """Камеры для жителя: только свой этаж, первый этаж и парковка."""
    house = House.objects.first()
    cameras = cameras_for(request.user)
    rows = []

    streams_error = None
    try:
        live = {stream.get("path"): stream for stream in fetch_streams(house=house)}
    except VhsError as exc:
        live = {}
        streams_error = str(exc)

    for camera in cameras:
        rows.append(
            {
                "camera": camera,
                "stream": live.get(camera.stream_path) if camera.stream_type == Camera.StreamType.VHS else None,
                "direct_url": camera.source_url if camera.is_direct else "",
                "is_parking": camera.place == Camera.Place.PARKING,
            }
        )

    return render(
        request,
        "video/my_cameras.html",
        {
            "rows": rows,
            "streams_error": streams_error,
            "security_ready": security_available(house=house),
            "security_url": security_url(house),
            "house": house,
        },
    )
