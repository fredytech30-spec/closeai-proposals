from django.urls import path

from proposals import views

urlpatterns = [
    path("health/", views.health_check, name="health-check"),
    path("schema/", views.api_schema, name="api-schema"),
    path("docs/", views.api_docs, name="api-docs"),
    path("proposals/", views.proposal_list, name="proposal-list"),
    path("proposals/analytics/", views.proposal_analytics, name="proposal-analytics"),
    path("proposals/export.csv", views.proposal_export_csv, name="proposal-export-csv"),
    path("proposals/generate/", views.proposal_generate, name="proposal-generate"),
    path("proposals/<uuid:pk>/", views.proposal_detail, name="proposal-detail"),
    path("proposals/<uuid:pk>/duplicate/", views.proposal_duplicate, name="proposal-duplicate"),
    path("proposals/<uuid:pk>/events/", views.proposal_events, name="proposal-events"),
    path("proposals/<uuid:pk>/follow-up/", views.proposal_follow_up, name="proposal-follow-up"),
    path("proposals/<uuid:pk>/send/", views.proposal_send, name="proposal-send"),
    path("proposals/<uuid:pk>/sign/", views.proposal_sign, name="proposal-sign"),
    path("proposals/<uuid:pk>/pay-deposit/", views.proposal_pay_deposit, name="proposal-pay-deposit"),
    path("public/proposals/<str:token>/", views.public_proposal_detail, name="public-proposal-detail"),
    path("public/proposals/<str:token>/sign/", views.public_proposal_sign, name="public-proposal-sign"),
    path(
        "public/proposals/<str:token>/pay-deposit/",
        views.public_proposal_pay_deposit,
        name="public-proposal-pay-deposit",
    ),
]
