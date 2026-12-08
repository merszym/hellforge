from main.models import Reference, models
from main.forms import ReferenceForm
import re
import requests
import numpy as np
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import CreateView, ListView, UpdateView
from django.contrib.auth.mixins import (
    LoginRequiredMixin,
)  # this is for now, make smarter later
# this function needs citeproc and citeproc_styles
from io import StringIO
from citeproc.source.bibtex import BibTeX

# Import the citeproc-py classes we'll use below.
from citeproc import CitationStylesStyle, CitationStylesBibliography
from citeproc import formatter
from citeproc import Citation, CitationItem
from citeproc_styles import get_style_filepath


def render_single_citation(bibtex):
    # assume, that the reference contains a bibtex field...
    bib_source = BibTeX(StringIO(bibtex))
    
    #get style
    style_path = get_style_filepath('chicago-author-date')#("apa")
    bib_style = CitationStylesStyle(style_path)
    bibliography = CitationStylesBibliography(bib_style, bib_source, formatter.html)
    
    try:
        cit = Citation([CitationItem(set(bib_source.keys()).pop())])
        bibliography.register(cit)
        short = bibliography.cite(cit, print(""))
        short = short.replace("(","").replace(")","")

        html = str(bibliography.bibliography()[0])
        # enclose URL in <a> tags
        url_pattern = r'(https?://[^\s<]+)(?=\.)'

        result = re.sub(
            url_pattern,
            r'<a href="\1" target="_blank">\1</a>',
            html
        )

        return result, short
    except KeyError:
        return "Invalid DOI/BIBTEX", "Invalid"


def write_bibliography(references, with_keys=False):
    """
    the reference list (chicago author-date) and the in-text citations {pk: citation} of the references (with bibtex).
    with_keys: the entries as (pk, html), e.g. for the links of the in-text citations to the list
    """
    if len(references) == 0:
        return [],{}

    # I assume, that the references are all containing a bibtex field...
    bibs = "\n".join(x.bibtex for x in references)
    bib_source = BibTeX(StringIO(bibs))
    
    # import chicago style sheet
    style_path = get_style_filepath('chicago-author-date')#("apa")
    bib_style = CitationStylesStyle(style_path)
    
    bibliography = CitationStylesBibliography(bib_style, bib_source, formatter.html)
    
    # now register all references
    ## this dict is to store the in-text references e.g. (Müller et al, 2020)
    short_dict = {}

    for ref in references:
        try:
            cit = Citation([CitationItem(f'reference_{ref.pk}')])
            bibliography.register(cit)
            short_dict[ref.pk] = bibliography.cite(cit, print("Warn:Reference not yet with bibtex"))
        except TypeError:
            pass

    try:
        items = [str(item) for item in bibliography.bibliography()]
        if with_keys:
            # the keys are in the order of the rendered entries (reference_<pk>)
            return [(int(str(key).rsplit("_", 1)[1]), item) for key, item in zip(bibliography.keys, items)], short_dict
        return items, short_dict
    except (AttributeError, TypeError):
        return [],short_dict
        
    

def bibtex_replace_key(bibtex, pk):
    bibtex_mod = re.sub(r"\{(.*?),",fr"{{reference_{pk},",bibtex, 1)
    return bibtex_mod.strip()


def doi2bib(doi, pk):
    """
    - This function accesses the doi.org webpage to retrieve the bib-tex entry for a given doi, 
    - then replaces the tag with the entry ID
    - returns the bibtex as string
    """
    if doi.startswith("10"): 
        content = requests.get(f"https://www.doi.org/{doi}", headers={"Accept":"application/x-bibtex"}).content.decode('UTF-8')
        # replace the tag with the pk, so that it is always unique!
        if bool(re.search("Not Found", content)):
            return "{"+f"reference_{pk}, DOI NOT FOUND"+"}"
        return bibtex_replace_key(content, pk)
        

def find(kw):
    # find the best reference for a given search term
    if kw == kw:
        if ref := Reference.objects.filter(Q(short=kw) | Q(doi=kw)).first():
            return ref
        return "Not Found"
    return None


def get_modal(request):
    return render(
        request,
        "main/reference/reference-searchinput.html",
        {"origin": "editorjs", "editor": True},
    )


def get_popup(request):
    pk = int(request.GET.get("pk", False))
    obj = Reference.objects.get(pk=pk)
    title = request.GET.get("title", False)

    context = {"ref": obj, "pos": "bottom"}

    if obj.bibtex:
        _, short_dict = write_bibliography([obj])
        new_title = short_dict[pk]
        # make sure to render it correctly. If the original "title" was not in parantheses
        # remove the parantheses from the new title
        if not re.match(r"\(.*\)", title):
            new_title = new_title.replace("(","").replace(")","")
        context.update({"title": new_title})
    
    else:
        title = request.GET.get("title", False)
        context.update({"title": title})

    return render(request, "main/reference/reference-popup.html", context)


## References ##
class ReferenceCreateView(LoginRequiredMixin, CreateView):
    model = Reference
    form_class = ReferenceForm
    template_name = "main/reference/reference_form.html"


class ReferenceUpdateView(LoginRequiredMixin, UpdateView):
    model = Reference
    form_class = ReferenceForm
    template_name = "main/reference/reference_form.html"


urlpatterns = [
    path("modal", get_modal, name="ajax_ref_modal_get"),
    path("popup", get_popup, name="ajax_ref_popup_get"),
    path("create", ReferenceCreateView.as_view(), name="ref_add"),
    path("edit/<int:pk>", ReferenceUpdateView.as_view(), name="ref_update"),
]
