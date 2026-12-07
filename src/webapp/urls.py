from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    # Canonical data browsing
    path("browse/", views.browse_fullframes, name="browse_fullframes"),
    path("rois/", views.browse_rois, name="browse_rois"),
    # Pipeline & management
    path("ffids/", views.ffid_list, name="ffid_list"),
    path("ffids/table/", views.ffid_table_partial, name="ffid_table_partial"),
    path("inbox/adopt/", views.inbox_adopt_modal, name="inbox_adopt_modal"),
    path("ffids/<str:ffid>/", views.ffid_detail, name="ffid_detail"),
    path(
        "ffids/<str:ffid>/batches/<str:kind>/<path:batch_key>/",
        views.batch_detail,
        name="batch_detail",
    ),
    path("objects/<str:entity_id>/", views.object_detail, name="object_detail"),
    path(
        "provenance/envelope/<str:entity_id>/",
        views.provenance_envelope_modal,
        name="provenance_envelope_modal",
    ),
    path("flows/", views.flows, name="flows"),
    path(
        "flows/launch/<str:deployment_name>/",
        views.flow_launch_modal,
        name="flow_launch_modal",
    ),
    path("models/", views.models_page, name="models_page"),
    path("models/register/", views.register_model_action, name="register_model"),
    path("models/<str:sha256>/retire/", views.retire_model_action, name="retire_model"),
    path("labelstudio/", views.labelstudio_projects, name="labelstudio_projects"),
    path(
        "labelstudio/<int:pk>/delete/",
        views.labelstudio_project_delete,
        name="labelstudio_project_delete",
    ),
    # Same-origin media proxy for S3 imagery (keeps strict CSP)
    path("media/s3/<path:s3_key>", views.s3_media_proxy, name="s3_media_proxy"),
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
