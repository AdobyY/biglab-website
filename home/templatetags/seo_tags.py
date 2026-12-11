from django import template

from config.seo import page_metadata

register = template.Library()


@register.simple_tag(takes_context=True)
def search_metadata(context):
    return page_metadata(
        context.get("request"), context.get("page"),
        context.get("research_collection_name"), context.get("collection_section"),
    )
