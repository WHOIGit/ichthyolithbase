from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    # Canonical data browsing
    path("browse/", views.browse_fullframes, name="browse_fullframes"),
    path("rois/", views.browse_rois, name="browse_rois"),
    # Provenance & pipeline operations
    path("provenance/", views.provenance, name="provenance"),
    path("flows/", views.flows, name="flows"),
    path("ops/", views.ops, name="ops"),
    # Account & auth
    path("login/", auth_views.LoginView.as_view(template_name="webapp/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("me/", views.me, name="me"),
    path(
        "me/password/",
        auth_views.PasswordChangeView.as_view(
            template_name="webapp/password_change.html", success_url="/me/password/done/"
        ),
        name="password_change",
    ),
    path(
        "me/password/done/",
        auth_views.PasswordChangeDoneView.as_view(template_name="webapp/password_change_done.html"),
        name="password_change_done",
    ),
]
