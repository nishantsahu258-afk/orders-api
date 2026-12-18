from rest_framework.pagination import PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Page-number pagination shared by every list endpoint.

    Clients can request ``?page_size=N`` up to ``max_page_size``; larger values
    are capped and invalid values fall back to the default page size.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
