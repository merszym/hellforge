// This is all related to the person-list view

// the form of a contact is loaded into the details when its row is clicked (htmx, see person_row.html).
// after a change of the contact: reload its form and its row in the list
var formUrl = function(id){ return `/contact/form/${id}` }
var rowUrl = function(id){ return `/contact/row/${id}` }
function reloadPerson(id, withForm){
    if(withForm){ htmx.ajax('GET', formUrl(id), {target: `#person_form_${id}`, swap: 'outerHTML'}) }
    htmx.ajax('GET', rowUrl(id), {target: `#trperson_${id}`, swap: 'outerHTML'})
}
// the changes in the form by htmx (add/remove an affiliation): the row shows the affiliations.
// (beforeSwap: afterwards, the element of the request is removed by the swap and its events don't reach the body)
document.body.addEventListener('htmx:beforeSwap', function(e){
    var elt = e.detail.elt, form = elt.closest && elt.closest('.person_form')
    var verb = (e.detail.requestConfig || {}).verb
    // (not after deleting the contact: the page reloads)
    if(form && verb === 'post' && e.detail.xhr.status < 400 && !elt.classList.contains('generic_delete')){
        reloadPerson(form.dataset.pk, false)
    }
});

$('#contact-list-search').on("keyup paste input", function() {
    var value = $("#contact-list-search").val().toLowerCase();
    $("tr").filter(function() {
        if($(this).text().toLowerCase().indexOf(value) > -1){
            $(this).show()
        } else {
            $(this).hide()
        }
    });
});

// Update a Persons personal information
$("body").on('click', '.update_person', function(){
    var id = $(this).attr('data-x').split('_')[1]
    var form = $(`#formdata_${id}`)[0];

    var formdata = new FormData(form);
    formdata.append('instance_x', $(this).attr('data-x')); //Person

    $.ajax({
        type: "POST",
        processData: false,
        contentType: false,
        url: $(this).attr('data-url'),
        data: formdata,
        }).done(function(){
            reloadPerson(id, true)
        });
})

//Add a person from the search String
$('body').on('click','#create_person_from_string', function(){
    var formdata = new FormData();
    var search_string = $("#contact-list-search").val()
    formdata.append('csrfmiddlewaretoken',$('[name=csrfmiddlewaretoken]').val())
    formdata.append('person_search', search_string)

    $.ajax({
        type: "POST",
        processData: false,
        contentType: false,
        data: formdata,
        url: $(this).attr("data-url"),
        success: function(data) {
            // do right later
            location.reload()
        }
    });
});
