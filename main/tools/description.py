from main.models import Person, Author, Description, Reference, Gallery, Site
from main.tools.generic import get_instance_from_string, delete_x
from django.http import JsonResponse,FileResponse, StreamingHttpResponse
from django.urls import path
from django.views.generic import UpdateView
from django.views.decorators.csrf import csrf_exempt
import json
import io
from django.urls import reverse
from django.contrib.auth.decorators import (
    login_required,
)  # this is for now, make smarter later
from django.contrib.auth.mixins import (
    LoginRequiredMixin,
)  # this is for now, make smarter later
from main.tools.generic import get_instance_from_string
from django.shortcuts import render

def pdf_url_fetcher(url):
    """
    the files of the printed html (images, stylesheets): /media/ and /static/ are read from disk instead of over http
    (faster, and independent of the web-server). other urls as usual
    """
    import mimetypes
    import os
    from urllib.parse import urlparse, unquote
    from django.conf import settings
    from django.contrib.staticfiles import finders
    from weasyprint import default_url_fetcher

    path = unquote(urlparse(url).path)
    local = None
    media, static = "/" + settings.MEDIA_URL.strip("/") + "/", "/" + settings.STATIC_URL.strip("/") + "/"
    if path.startswith(media):
        local = os.path.join(settings.MEDIA_ROOT, path[len(media):])
    elif path.startswith(static):
        local = finders.find(path[len(static):]) or os.path.join(settings.STATIC_ROOT or "", path[len(static):])
    if local and os.path.isfile(local):
        with open(local, "rb") as file:
            return {"string": file.read(), "mime_type": mimetypes.guess_type(local)[0], "redirected_url": url}
    return default_url_fetcher(url)


def write_pdf(request, html):
    """the pdf of the html (weasyprint): images at 150 dpi, jpeg quality 85, only the used parts of the fonts"""
    from weasyprint import HTML

    buffer = io.BytesIO()
    HTML(string=html, base_url=request.build_absolute_uri("/"), url_fetcher=pdf_url_fetcher).write_pdf(
        buffer,
        optimize_images=True,
        uncompressed_pdf=False,
        jpeg_quality=85,
        dpi=150,
        full_fonts=False,
    )
    buffer.seek(0)
    return buffer


def combine_pdf(request):
    """
    from a project, the pdf of all project-site descriptions: one html document (the descriptions one after
    the other, each on new pages, and the references of all descriptions at the end), printed at once.
    (the fonts and styles are in the pdf only once)
    """
    from django.template.loader import render_to_string
    from main.tools.projects import get_project

    project = get_project(request)
    # the descriptions of the sites in the project (without the ones that are opted out)
    # (in the order of the sites, as before)
    descriptions = [Description.objects.filter(project=project, site=site).first() for site in Site.objects.filter(project=project)]
    descriptions = [x for x in descriptions if x is not None and not x.exclude_from_print]
    bodies = [render_description(request, description.pk, tostring=True, body_only=True) for description in descriptions]
    # the references of all descriptions: one list at the end
    from main.models import Reference
    reference_items, short_dict, remaining_references = bibliography(
        Reference.objects.filter(description__in=[x.pk for x in descriptions]).distinct()
    )
    html = render_to_string("main/description/description-print-combined.html", {
        "bodies": bodies, "reference_items": reference_items, "remaining_references": remaining_references,
    })

    filename = str(project.name).lower().replace(" ", "_")
    return FileResponse(
        write_pdf(request, html),
        content_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="hellforge-{filename}.pdf"'},
    )


def print_html(request, pk, returnbuffer=False):
    """the pdf of a description (weasyprint)"""
    buffer = write_pdf(request, render_description(request, pk, tostring=True))
    if returnbuffer:
        return buffer
    return FileResponse(
        buffer,
        content_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=hellforge_pdf-printout.pdf"},
    )


# Get description json for detail views in editor.js
def get_description_content(request):
    description = Description.objects.get(pk=int(request.GET.get("id")))
    if hasattr(description, "gallery") == False:
        # TODO: move to signals, each description should have a Gallery by default
        tmp = Gallery(description=description)
        tmp.save()
    return JsonResponse(
        json.loads(description.content)
        if description.content
        else {"empty": True, "model": request.GET.get("model")}
    )


@csrf_exempt
def save_description(request):
    description = Description.objects.get(pk=int(request.GET.get("id")))

    data = json.loads(request.POST.get("data"))
    description.content = json.dumps(data)
    # this is used to get to the detail view of the correct model
    origin = request.POST.get("origin", None)

    # now save the site references
    ## clear the reference field
    description.ref.clear()
    for refpk in set(request.POST.get("references").split(",")):
        try:
            pk = int(refpk)
            ref = Reference.objects.get(pk=pk)
            description.ref.add(ref)
        except:  # TODO: What kind of error do I expect?
            continue

    description.save()

    if origin != "null":
        model = origin.split("_")[0]
    else:
        model = "site"

    goto = {
        "site": "site_detail",
        "project": "main_project_detail",
        "culture": "culture_detail",
    }
    model_kwargs = {
        "site": {"pk": description.content_object.id},
        "culture": {"pk": description.content_object.id},
        "project": {
            "namespace": getattr(description.content_object, "namespace", None)
        },
    }

    return JsonResponse(
        {
            "data": True,
            "redirect": reverse(goto[model], kwargs=model_kwargs[model]),
        }
    )


class DescriptionUpdateView(LoginRequiredMixin, UpdateView):
    model = Description
    template_name = "main/description/description_update.html"
    extra_context = {"readonly": False, "available_persons": Person.objects.all()}
    fields = []

    def get_context_data(self, **kwargs):
        context = super(DescriptionUpdateView, self).get_context_data(**kwargs)
        context.update(self.extra_context)
        return context


@login_required
def create_and_add_author(request):
    """
    create an author and add it to an instance_y in the request
    """
    description = get_instance_from_string(request.POST.get("instance_y"))

    # For the author first get or create a Person
    person, created = Person.objects.get_or_create(name=request.POST.get("person"))
    author = Author(
        person=person,
        description=description,
        position=int(request.POST.get("position")),
    )
    author.save()

    return JsonResponse({"status": True})


def render_references(html_doc, short_dict, linked=()):
    """
    the in-text citations (<reference-tag id=pk>): the citation of the reference, a link to its entry in the
    reference list (#reference-<pk>) for the references in the list (linked)
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_doc, 'html.parser')
    for tag in soup.find_all('reference-tag'):
        try: #might not have a bibtex
            ref = short_dict[int(tag.get('id'))]
            ref = ref.replace("(","").replace(")","")
            tag.string.replace_with(str(ref))
        except (KeyError, AttributeError, ValueError):
            pass
        try:
            pk = int(tag.get('id'))
        except (TypeError, ValueError):
            continue
        if pk in linked:
            link = soup.new_tag("a", href=f"#reference-{pk}")
            link["class"] = "reference-link"
            for child in list(tag.contents):
                link.append(child.extract())
            tag.append(link)
    # image suptitles are also only present in the placeholder
    for img in soup.find_all("div", class_="image-tool__caption"):
        img.string = img.get("data-placeholder")
        img["class"]="image-tool__caption cdx-input"
        
    return str(soup)


def bibliography(references):
    """
    the reference list of the references (queryset): (the rendered references [(pk, html)] (sorted),
    {pk: in-text citation}, the references without bibtex or rendered html)
    """
    from main.tools.references import write_bibliography

    # the references with bibtex or already parsed HTML
    parsed_references = references.filter(parsedHTML__isnull=False)
    bibtex_references = references.filter(bibtex__isnull=False).exclude(bibtex__exact="").filter(parsedHTML__exact="")
    remaining_references = references.exclude(id__in=parsed_references.values_list('id', flat=True)).exclude(id__in=bibtex_references.values_list('id', flat=True))
    reference_items, short_dict = write_bibliography(bibtex_references, with_keys=True)

    # update the short_dict with the inlineParse
    short_dict.update({
        ref.pk: ref.parsedInline for ref in bibtex_references
    })
    reference_items.extend([(x.pk, x.parsedHTML) for x in parsed_references])
    reference_items.sort(key=lambda item: item[1])
    return reference_items, short_dict, remaining_references


# Get description json for detail views in editor.js
def render_description(request, pk, tostring=False, body_only=False):
    from pyeditorjs import EditorJsParser

    origin = request.GET.get("origin", None)
    description = Description.objects.get(pk=int(pk))
    reference_items, short_dict, remaining_references = bibliography(description.ref.all())

    #Render the html in backend instead of frontend, required for pdf-export
    try:
        editor_js_data = json.loads(description.content)
        parser = EditorJsParser(editor_js_data)
        html = parser.html(sanitize=False)

        #replace the reference-tags and do some manual cleanup, because this is not done by the HTMLParser 
        # (the citations link to the entries of the reference list)
        linked = {pk for pk, item in reference_items} | set(remaining_references.values_list("pk", flat=True))
        html2 = render_references(html, short_dict, linked)

    except TypeError: # description.content == null
        html2 = ""
        pass

    header="Description"
    #for printing, print the site
    if description.content_object:
        header=description.content_object

    context = {
        "description": description,
        "rendered_description": html2,
        "model": "site",
        "header": header,
        "origin": origin,
        "object": description,
        "reference_items": reference_items,
        "remaining_references":remaining_references
    }

    if tostring:
        # this is for printing only
        from django.template.loader import render_to_string
        context.update({"print": True})
        if body_only:  # without the page around it and the references (the combined pdf of a project)
            context["base_template"] = "main/description/print-body.html"
            context["hide_references"] = True
        return render_to_string("main/description/description_render.html", context)

    return render(request, "main/description/description_render.html", context)


urlpatterns = [
    path("edit/<int:pk>", DescriptionUpdateView.as_view(), name="main_descr_update"),
    path("add-author", create_and_add_author, name="main_description_author_add"),
    path("save", save_description, name="ajax_description_save"),
    path("get-content", get_description_content, name="ajax_description_get"),
    path(
        "render_description/<int:pk>",
        render_description,
        name="main_render_description",
    ),
    path("print-html/<int:pk>", print_html, name="main_description_print"),
    path("combine-pdf", combine_pdf, name="main_description_combinepdf")
]
