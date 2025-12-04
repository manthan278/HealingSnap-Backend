$(document).ready(function () {
    initializeBannersTable();
    initializeEventListeners();
    initializeValidation();
});

let table = null;
let oldImageSrc = '';

function initializeEventListeners() {
    $("#createBannerButton").click(function () {
        resetBannerForm();
        $("#bannerModalLabel").text("Create Banner");
        $("#udpate_create").text("Create");
        $('#bannerModal').modal('show');
    });

    $(document).on("click", ".editBannerButton", async function () {
        const bannerId = $(this).data("id");
        resetBannerForm();
        await fetchBannerData(bannerId);
        $("#bannerModalLabel").text("Update Banner");
        $("#udpate_create").text("Update");
        $('#bannerModal').modal('show');
    });

    $(document).on("click", ".deleteBannerButton", function () {
        window.selectedBannerId = $(this).data("id");
        $('#DoctorbannerModal').modal('show');
    });

    $("#confirm_banner_delete").click(async function () {
        await deleteBanner(window.selectedBannerId);
        $('#DoctorbannerModal').modal('hide');
    });

    $("#internalRadio").change(() => toggleLinkFields(true));
    $("#externalRadio").change(() => toggleLinkFields(false));
}

function resetBannerForm() {
    const bannerForm = $("#bannerForm");
    bannerForm[0].reset();
    $("#bannerId").val("");
    $("#internalLinkGroup").removeClass("is-invalid");
    $("#previewContainer").addClass("d-none");
    $("#imagePreview").attr("src", "");
    $(".image-preview").remove();
    $(".form-file-input").prop("required", true);
    toggleLinkFields(false);
}

function toggleLinkFields(isInternal) {
    console.log(isInternal, "===");
    
    if (isInternal) {
        $("#internalLinkGroup").show();
        $("#externalLinkGroup").hide();
        $('[name="external_link"]').val('');
        $("#internalRadio").prop("checked", true);

    } else {
        $("#internalLinkGroup").hide();
        $("#externalLinkGroup").show();
        $('[name="internal_link"]').val('');
        $("#externalRadio").prop("checked", true);

        
    }
}

async function fetchBannerData(bannerId) {
    try {
        const response = await fetch(`/admin/banner/${bannerId}`);
        const result = await response.json();
        if (response.ok) {
            populateBannerForm(result.banner);
        } else {
            alert(result.message || "Failed to fetch banner data.");
        }
    } catch (error) {
        alert("Something went wrong. Please try again.");
    }
}

function populateBannerForm(banner) {

    oldImageSrc = banner.file || ''; 


    $("#bannerId").val(banner.id);
    $('[name="order"]').val(banner.order || '');
    $('[name="location"]').val(banner.location || '');
    $('[name="display_screen"]').val(banner.tab || '');
    $('[name="internal_link"]').val(banner.internal_link ? banner.internal_link.id : '');
    $('[name="external_link"]').val(banner.external_link || '');
    $('#doctor_search').val(banner.internal_link ? banner.internal_link.id : '').trigger('change');

    toggleLinkFields(!!banner.internal_link);

    if (banner.file) {
        $("#imagePreview").attr("src", banner.file).show();
        $("#previewContainer").removeClass("d-none");
    } else {
        $("#imagePreview").attr("src", "").hide();
        $("#previewContainer").addClass("d-none");
    }

    $("#bannerImage").val("");

}

async function deleteBanner(bannerId) {
    try {
        const response = await fetch(`/admin/delete-banner/${bannerId}`, { method: "POST" });
        const result = await response.json();
        if (result.success) {
            table.ajax.reload(null, false)
        }
    } catch (error) {
        alert("Something went wrong. Please try again.");
    }
}

function initializeValidation() {
    $("#bannerForm").validate({
        rules: {
            file: {
                required: function () {
                    return $('#bannerId').val() === "";
                },
                extension: "jpg|jpeg|png|webp"
            },
            order: {
                required: true,
                digits: true,
                min: 1,
                maxlength: 9
            },
            linkType: { required: true },
            location: { required: true },
            display_screen: { required: true },
            internal_link: { required: "#internalRadio:checked" },
            external_link: { required: "#externalRadio:checked", url: true }
        },
        messages: {
            file: "Please upload a valid image (jpg, jpeg, png, webp).",
            order: "Enter a positive number.",
            location: "Select a location.",
            display_screen: "Select a display screen.",
            linkType: "Select a link type.",
            internal_link: "Provide an internal link.",
            external_link: "Provide a valid external link."
        },
        errorElement: "span",
        errorClass: "text-danger small",
        highlight: function (element) {
            $(element).addClass("is-invalid");
        },
        unhighlight: function (element) {
            $(element).removeClass("is-invalid");
        },
        submitHandler: function (form, event) {
            event.preventDefault();
            let formData = new FormData();
            let data = {};

            $("#bannerForm").serializeArray().forEach(field => {
                if (field.name !== "file" || field.name !== "banner_id") {
                    data[field.name] = field.value;
                }
            });

            data.internal_link = data.internal_link || null;
            data.external_link = data.external_link || null;

            formData.append("request", JSON.stringify(data));
            const fileInput = $("#bannerImage")[0];
            if (fileInput && fileInput.files.length > 0) {
                formData.append("file", fileInput.files[0]);
            }
            const banner_id = $("#bannerId").val();
            const url = banner_id ? `/admin/update-banner/${banner_id}` : "/admin/create-banner";
            const method = banner_id ? "PUT" : "POST";
            const buttonLabel = banner_id ? "Update" : "Create";

            $("#udpate_create").html('<div class="spinner-border text-light"></div>');
            $(".banner_error_msg").text('')
            $(".banner_error_msg").removeClass('text-success')
            $(".banner_error_msg").removeClass('text-danger')

            $.ajax({
                url: url,
                type: method,
                data: formData,
                processData: false,
                contentType: false,
                success: function (result) {
                    $("#udpate_create").html(buttonLabel);
                    $(".spinner-border").remove();
                    var messageClass;
                    if (result.success){
                        messageClass = 'text-success';
                        $(".banner_error_msg").addClass(messageClass).text(result.message);
                        
                        setTimeout(() => {
                            $('#bannerModal').modal('hide');
                            $(".banner_error_msg").text('')
                            resetBannerForm()
        
                            table.ajax.reload(null, false);
                        }, 1000);
                    }
                    else{
                        messageClass = 'text-danger';
                        $(".banner_error_msg").addClass(messageClass).text(result.message);
                    }

                    
                    
                    
                },
                error: function (xhr) {
                    var messageClass = 'text-danger';
                    $(".banner_error_msg").addClass(messageClass).text(`${xhr.responseJSON?.message || "Something went wrong."}`);
                    $("#udpate_create").html(buttonLabel);
                }
            });

            return false;
        }
    });

    $("#bannerModal").on("hidden.bs.modal", function () {
        $("#bannerForm").validate().resetForm();
        $("#bannerForm")[0].reset();
        $(".is-invalid").removeClass("is-invalid");

        $(".banner_error_msg").removeClass('text-danger');
        $(".banner_error_msg").removeClass('text-success');
        $(".banner_error_msg").text('')
        $("#previewContainer").addClass("d-none");
    });
}



function initializeBannersTable(){
    if (table) {
        table.destroy();
        $('#bannerDataTable').empty();
    }

    table = $('#bannerDataTable').DataTable({
        processing: true,
        serverSide: true,
        ajax: {
            url: '/admin/banner-management',
            type: 'GET',
            beforeSend: function(xhr) {
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest'); 
            },
            data: d => {
                d.page = (d.start / d.length) + 1;
                d.per_page = d.length;
            },
            error: function(xhr, error, thrown) {
                if (xhr.status === 401) {
                    window.location.href = "/admin/login";
                } else {
                    alert("Something went wrong: " + thrown);
                }
            }
        },
        drawCallback: function(response) {
            if (response && response.detail === "Unauthorized") {
                window.location.href = "/admin/login";
            }
        },    
        columns: [
            { data: "file", title: "Banner Image", render: function (data) {
                return `<a href='${data}' target='_blank'><img src="${data}" alt="Banner" width="150" height="auto"></a>`;
            }},
            { data: "order", title: "Order" },
            { data: "screen", title: "Display Screen" },
            { data: "location", title: "Display Location" },
            { 
                data: "internal_link", 
                title: "Redirect Location (Doctor)", 
                render: function (data) {
                    if (typeof data === "object" && data !== null) {
                        return `<a href="/admin/doctor-profile/${data.user_id}" target="_blank">${data.full_name}</a>`;
                    }
                    return "N/A";
                }
            },
            { data: "external_link", title: "Redirect Location (External)", render: function (data) {
                return data !== "N/A" ? `<a target="_blank" href="${data}">Click Here</a>` : "N/A";
            }},
            
            { data: "actions", title: "Actions", render: function (data, type, row) {
                return `
                    <div class="d-flex">
                        <button class="btn btn-info btn-circle btn-sm editBannerButton" title="Edit Banner" data-id="${row.id}" style="margin-right: 5px;">
                            <i class="fa fa-edit"></i>
                        </button>
                        <button class="btn btn-danger btn-circle btn-sm deleteBannerButton" title="Delete Banner" data-id="${row.id}">
                            <i class="fa fa-times-circle"></i>
                        </button>
                    </div>`;
            }}
        ],
        ordering: false,
        language: {
            emptyTable: "No Banners To Display."
        }
    });

}

$("#udpate_create").on("click", function (e) {
    e.preventDefault();
    $("#bannerForm").submit();
    $(".banner_error_msg").text('')
});

$("#bannerImage").change(function (e) {
    const file = e.target.files[0];
    if (file) {
        const reader = new FileReader();
        reader.onload = function (event) {
            $("#imagePreview").attr("src", event.target.result).show();
            $("#previewContainer").removeClass("d-none");
        };
        reader.readAsDataURL(file);
    }
});

