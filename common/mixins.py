class OrganisationScopedQuerysetMixin:
    """Restrict every queryset to the authenticated user's organisation.

    Detail routes resolve objects through this queryset, so an ID that belongs
    to another organisation produces the same 404 as an ID that does not exist.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.filter(organisation=self.request.user.organisation)
