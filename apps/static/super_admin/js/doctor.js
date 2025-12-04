$(document).ready(function () {
    initializeDoctorTable();
    
});

let table = null;
var actionType = ""; 



function initializeDoctorTable() {
    if (table) {
        table.destroy();
        $('#doctorsTable').empty();
    }

    table = $('#doctorsTable').DataTable({
        processing: true,
        serverSide: true,
        ajax: {
            url: '/admin/doctors-management',
            type: 'GET',
            beforeSend: function(xhr) {
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest'); 
            },
            data: d => {
                d.page = (d.start / d.length) + 1;
                d.per_page = d.length;
            },
            error: function(xhr, error, thrown) {
                console.log("AJAX error triggered", xhr.status);

                if (xhr.status === 401) {
                    window.location.href = "/admin/login";
                } 
                else {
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
            { data: "name", title: "Name"},
            { data: "email", title: "Email" },
            { data: "number", title: "Phone Number" },
            { data: "status", title: "Status", 
                orderable: true,
                render: (data, type, row) => {
                    let statusHtml = '';

                    if (row.is_verified === null) {
                        statusHtml = `<span class="badge badge-warning p-1">Pending</span>`;
                    }
                    else if (row.is_verified === false) {
                        statusHtml = `<span class="badge badge-warning p-1">Rejected</span>`;
                    }  
                    else if (row.status) {
                        statusHtml = `<span class="badge badge-success p-1">Active</span>`;
                    } else {
                        statusHtml = `<span class="badge badge-danger p-1">Inactive</span>`;
                    }

                    return statusHtml;
                } 
            },
            { data: "created_at", title: "Created Date" },
                 
            { data: "actions", title: "Actions", render: function (data, type, row) {
                let buttons = '';

                if (row.is_verified === null) {
                    buttons += `
                        <button type="button" class="btn btn-success btn-circle btn-sm performDoctorAction m-1"
                                data-toggle="modal"
                                data-target="#DoctorConfirmModal"
                                data-title="Are you sure you want to approve this profile?"
                                data-heading="Approve Profile"
                                data-profile-id="${row.profile_id}"
                                data-btn-text="Approve"
                                data-action="approve"
                                title="Approve profile">
                            <i class="fas fa-check"></i>
                        </button>
                        <button type="button" class="btn btn-danger btn-circle btn-sm performDoctorAction m-1"
                                data-toggle="modal"
                                data-target="#DoctorConfirmModal"
                                data-title="Are you sure you want to reject this profile?"
                                data-heading="Reject Profile"
                                data-action="disapprove"
                                data-btn-text="Reject"
                                data-profile-id="${row.profile_id}"
                                title="Reject profile">
                            <i class="fa fa-times-circle"></i>
                        </button>
                    `;
                } else if (row.is_verified === false) {
                    buttons += `
                        <button type="button" class="btn btn-success btn-circle btn-sm performDoctorAction m-1"
                                data-toggle="modal"
                                data-target="#DoctorConfirmModal"
                                data-title="Are you sure you want to approve this profile?"
                                data-heading="Approve Profile"
                                data-profile-id="${row.profile_id}"
                                data-btn-text="Approve"
                                data-action="approve"
                                title="Approve profile">
                            <i class="fas fa-check"></i>
                        </button>
                    `;
                }
        
                buttons += `
                    <a href="/admin/doctor-profile/${row.id}" title="Edit profile" 
                       class="btn btn-info btn-circle btn-sm edit_profile_button_${row.id} m-1">
                        <i class="fa fa-edit"></i>
                    </a>
                `;
        
                return buttons;
            }}
        ],
        ordering: false,
        language: {
            emptyTable: "No Doctors"
        }
    });
}


$(document).on('click', '.performDoctorAction', function(){
    let actionType = $(this).data('action');
    let profileId = $(this).data('profile-id');
    let title = $(this).data('title');
    let heading = $(this).data('heading');
    let button_text = $(this).data('btn-text');
    $('#doctor_confirm_modal').text(heading);
    $('#modal-body-content').find('h6').html(title);
    $('#confirmAction').html(button_text)
    $('.doctorProfileActionForm').find('input[name="action_type"]').val(actionType);
    $('.doctorProfileActionForm').find('input[name="profile_id"]').val(profileId);
})

$(document).on('click', '#confirmAction', function(event){
    var formData = new FormData(document.getElementsByClassName('doctorProfileActionForm')[0])
    let tag = '<div class="spinner-border text-light"></div>';
    $("#confirmAction").html(tag);
    $.ajax({
        url: '/admin/update-doctor-verification',
        type: 'POST',
        data: formData,
        contentType: false,
        processData: false,
        success: function (response) {
            if (response.success) {
                $('#DoctorConfirmModal').modal('hide');

                table.ajax.reload(null, false);
            }
        },
        error: function (xhr, status, error) {
            alert("An error occurred: " + error);
            $('#DoctorConfirmModal').modal('hide');
        }
    });
    event.preventDefault()
});