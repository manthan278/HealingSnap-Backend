
function validateProfilePicture(input) {
    const ALLOWED_FILE_EXTENSIONS = ['.jpg', '.jpeg', '.png'];

    var file = input.files[0];
    var errorMessageElement = $('#error_profile_picture');

    if (file) {
        var fileSize = file.size / 1024 / 1024; // Size in MB
        var fileExtension = file.name.slice(((file.name.lastIndexOf(".") - 1) >>> 0) + 2).toLowerCase();

        if (!ALLOWED_FILE_EXTENSIONS.includes('.' + fileExtension)) {
            errorMessageElement.text("Invalid file type. Allowed types are: JPG, JPEG, PNG.");
            input.value = ''; // Clear input
        } else if (fileSize > 1) {
            errorMessageElement.text("Profile picture size should not exceed 1MB.");
            input.value = ''; // Clear input
        } else {
            errorMessageElement.text('');
        }

        setTimeout(() => errorMessageElement.text(''), 5000);
    }
}

//video validation
function validateVideo(input) {
    const ALLOWED_VIDEO_MIME_TYPES = ["video/mp4", "video/mpeg", "video/avi", "video/mov", "video/webm"];
    const ALLOWED_VIDEO_EXTENSIONS = ['.mp4', '.mpeg', '.avi', '.mov', '.webm'];

    var file = input.files[0];
    var errorMessageElement = $('#error_upload_video');

    if (file) {
        var fileSize = file.size / 1024 / 1024; // Size in MB
        var fileExtension = file.name.slice(((file.name.lastIndexOf(".") - 1) >>> 0) + 2).toLowerCase();
        var fileMimeType = file.type;
        // Check for allowed MIME type and file extension
        if (!ALLOWED_VIDEO_MIME_TYPES.includes(fileMimeType)) {
            errorMessageElement.text("Invalid video type. Allowed types are: MP4, MPEG, AVI, MOV, WebM.");
            input.value = ''; // Clear input
        }
        else if (fileSize > 5) {
            errorMessageElement.text("Video file size should not exceed 5MB.");
            input.value = ''; // Clear input
        } else {
            errorMessageElement.text('');
        }
        var reader = new FileReader();
            reader.onload = function (e) {
                if($(".video-action-wraper").length > 0) {
                    $('#videoPlayer source').attr('src', e.target.result);
                $('#videoPlayer')[0].load();
                }else{
                  $('#newVideoPreview').attr('src', e.target.result);
                $('#newVideoContainer').show(); // Show preview
                }

            };
            reader.readAsDataURL(file);

        setTimeout(() => errorMessageElement.text(''), 5000); // Clear after 3 seconds
    }
}

function removeNewvideo(event) {
    event.preventDefault();
     $('#newVideoPreview').attr('src', '');
    $('#newVideoPreview')[0].load();
    $('#video').val('');
    $(this).hide();
    $('#newVideoContainer').hide();
}

function validateProfileDoctorPicture(input) {
    const ALLOWED_FILE_EXTENSIONS = ['.jpg', '.jpeg', '.png'];

    var file = input.files[0];
    var errorMessageElement = $('#error_profile_picture');
    if (file) {
        var fileSize = file.size / 1024 / 1024; // Size in MB
        var fileExtension = file.name.split('.').pop().toLowerCase();

        // Check file extension and size
        if (!ALLOWED_FILE_EXTENSIONS.includes('.' + fileExtension)) {
            errorMessageElement.text("Invalid file type. Allowed types are: JPG, JPEG, PNG.");
            input.value = ''; // Clear input
            return;
        } else if (fileSize > 1) {
            errorMessageElement.text("Profile picture size should not exceed 1MB.");
            input.value = ''; // Clear input
            return;
        } else {
            errorMessageElement.text('');
        }

        // Show new image preview
        var reader = new FileReader();
        reader.onload = function (e) {
            if($("#imagePreview").length > 0) {
            $('#imagePreview').attr('src', e.target.result);
            }else{
             $('#newImageContainer').show();
             $('#newImagePreview').attr('src', e.target.result);
            }

        };
        reader.readAsDataURL(file);

        setTimeout(() => errorMessageElement.text(''), 5000);
    }
}

// Function to remove ONLY the newly uploaded image preview
function removeNewprofileImage(event) {
    event.preventDefault();
    $('#profile_picture').val('');
    $('#newImagePreview').attr('src', '');
    $('#newImageContainer').hide();
}

//certificates validations
function validateCertifications(input) {
    if (!input || !input.files) {
        return; // Exit the function if input is invalid
    }

    var files = input.files; // New files selected
    var errorMessageElement = $('#error_upload_certifications');

    // Clear previous error message
    errorMessageElement.text('');

    // Define allowed file types and max size (1MB)
    var allowedExtensions = ['.pdf', '.jpg', '.jpeg', '.png'];
    var maxFileSize = 1;
    var maxFilesAllowed = 10;

    var existingFilesCount = document.querySelectorAll('.certification-action-wraper img').length;

    // Filter valid files and ensure total files do not exceed max limit
    var validFiles = [];
    for (var i = 0; i < files.length; i++) {
        var file = files[i];
        var fileSize = file.size / 1024 / 1024; // File size in MB
        var fileExtension = '.' + file.name.split('.').pop().toLowerCase(); // Get file extension

        // Check if the file extension is allowed
        if (!allowedExtensions.includes(fileExtension)) {
            errorMessageElement.text('Only .pdf, .jpg, .jpeg, .png files are allowed.');
            continue; // Skip invalid files
        }

        // Check if the file size exceeds 1 MB
        if (fileSize > maxFileSize) {
            errorMessageElement.text('Each certification file must not exceed 1MB in size.');
            continue; // Skip files that are too large
        }

        // Add file to validFiles only if the total does not exceed the max allowed
        if (validFiles.length + existingFilesCount < maxFilesAllowed) {
            validFiles.push(file);
        } else {
            errorMessageElement.text(`You cannot upload more than ${maxFilesAllowed} certifications.`);
            break; // Stop processing if the limit is reached
        }
    }

    // Clear the input field if no valid files
    if (validFiles.length === 0) {
        input.value = '';
        return;
    }

    // Create a DataTransfer object to hold the valid files
    var dataTransfer = new DataTransfer();

    // Add valid files and display images
    validFiles.forEach(function (validFile) {
        dataTransfer.items.add(validFile);
        displayCertificationImage(validFile);
    });

    // Update the input.files property
    input.files = dataTransfer.files;
}

//new method fro certifications
function displayCertificationImage(file) {
    var reader = new FileReader();
    reader.onload = function (event) {
        var certificationContainer = document.getElementById('newcertificationContainer');

        // Create a new div for the certification
        var certificationDiv = document.createElement('div');
        certificationDiv.className = 'col-1 mb-3 certification-action-wraper common_action_wraper';

        // Create delete button
        var deleteButton = document.createElement('a');
        deleteButton.href = '#';
        deleteButton.className = 'btn text-danger btn-sm';
        deleteButton.onclick = function (e) {
            e.preventDefault();
            removeCertification(certificationDiv, file);
        };

        deleteButton.innerHTML = '<i class="fa fa-times-circle"></i>';

        // Create image element
        var img = document.createElement('img');
        img.src = event.target.result; // Set the image source to the file's data
        img.alt = 'Image Preview';
        img.style.display = 'block';
        img.style.width = '100px';
        img.style.height = '100px';
        img.style.objectFit = 'contain';
        img.style.border = '1px solid #f1f2f5';

        // Append delete button and image to the certification div
        certificationDiv.appendChild(deleteButton);
        certificationDiv.appendChild(img);
        certificationContainer.appendChild(certificationDiv);
    };
    reader.readAsDataURL(file); // Read the file as a data URL
}

function removeCertification(div, file) {
    var input = document.getElementById('certifications');
    var dataTransfer = new DataTransfer();

    // Loop through existing files and add them back to the DataTransfer object except the removed file
    for (var i = 0; i < input.files.length; i++) {
        if (input.files[i] !== file) {
            dataTransfer.items.add(input.files[i]);
        }
    }

    // Update the input.files property
    input.files = dataTransfer.files;

    // Remove the certification preview div
    div.remove();
}



//proof of qualication validation
function validateQualifications(input) {
    var files = input.files;
    var errorMessageElement = $('#error_upload_proof_of_qualifications');

    // Clear previous error message
    errorMessageElement.text('');

    // Allowed file extensions and size limit
    var allowedExtensions = ['.pdf', '.jpg', '.jpeg', '.png'];
    var maxFileSize = 1; // Maximum file size in MB
    var maxFilesAllowed = 10; // Maximum number of files

    // Count existing files
    var existingFilesCount = document.querySelectorAll('.qualification-action-wraper').length;

    // Validate files
    var validFiles = [];
    for (var i = 0; i < files.length; i++) {
        var file = files[i];
        var fileSize = file.size / 1024 / 1024; // File size in MB
        var fileExtension = '.' + file.name.split('.').pop().toLowerCase(); // Get file extension

        // Check if the file extension is allowed
        if (!allowedExtensions.includes(fileExtension)) {
            errorMessageElement.text('Only .pdf, .jpg, .jpeg, .png files are allowed.');
            continue;
        }

        if (fileSize > maxFileSize) {
            errorMessageElement.text('Each qualification proof file must not exceed 1MB in size.');
            continue;
        }

        // Check total file count before adding
        if (validFiles.length + existingFilesCount < maxFilesAllowed) {
            validFiles.push(file);
        } else {
            errorMessageElement.text(
                `You can not upload more than 10 qualifications.`
            );
            break;
        }
    }

    if (validFiles.length > 0) {
        var dataTransfer = new DataTransfer();

        validFiles.forEach(function (validFile) {
            dataTransfer.items.add(validFile);
            displayQualificationImage(validFile);
        });

        input.files = dataTransfer.files;
    } else {
        input.value = '';
    }
}

// Function to display a preview of uploaded qualifications
function displayQualificationImage(file) {
    var reader = new FileReader();
    reader.onload = function (event) {
        var qualificationContainer = document.getElementById('newqualificationContainer');

        // Create a new div for the qualification preview
        var qualificationDiv = document.createElement('div');
        qualificationDiv.className = 'col-1 mb-3 qualification-action-wraper common_action_wraper';

        // Create delete button
        var deleteButton = document.createElement('a');
        deleteButton.href = '#';
        deleteButton.className = 'btn text-danger btn-sm';
        deleteButton.onclick = function (e) {
            e.preventDefault();
            removeQualification(qualificationDiv, file);
        };

        deleteButton.innerHTML = '<i class="fa fa-times-circle"></i>';

        // Create image element
        var img = document.createElement('img');
        img.src = event.target.result;
        img.alt = 'Qualification Preview';
        img.style.display = 'block';
        img.style.width = '100px';
        img.style.height = '100px';
        img.style.objectFit = 'contain';
        img.style.border = '1px solid #f1f2f5';

        // Append elements
        qualificationDiv.appendChild(deleteButton);
        qualificationDiv.appendChild(img);
        qualificationContainer.appendChild(qualificationDiv);
    };
    reader.readAsDataURL(file);
}

// Function to remove a qualification preview
function removeQualification(qualificationDiv, file) {
    qualificationDiv.remove(); // Remove from DOM

    var input = document.getElementById('proof_of_qualifications');
    var dataTransfer = new DataTransfer();

    Array.from(input.files).forEach(function (f) {
        if (f !== file) {
            dataTransfer.items.add(f);
        }
    });

    input.files = dataTransfer.files;
}

if (typeof $.validator !== "undefined") {

$.validator.addMethod("ageRange", function(value, element) {
    // Remove periods and check if the value is a valid number
    const cleanedValue = value.replace(/\./g, '').trim();
    $(element).val(cleanedValue);
    const age = parseInt(cleanedValue, 10);
    const isNumeric = /^\d+$/.test(cleanedValue); // Check if the cleaned value is numeric

    return this.optional(element) || (isNumeric && age >= 1 && age <= 130);
}, "Age must be greater than 0 and not exceed 130.");
}
$(document).ready(function () {
    if ($("#profileForm").length) {
        $("#profileForm").validate({
            errorElement: "span",
            errorClass: "text-danger validation-error",
            highlight: function (element) {
                $(element).addClass("is-invalid");
            },
            unhighlight: function (element) {
                $(element).removeClass("is-invalid");
            },
            errorPlacement: function (error, element) {
                if (element.is("select")) {
                    error.insertAfter(element);
                } else if (element.attr("type") === "file") {
                    error.insertAfter("#imagePreview");
                } else {
                    error.insertAfter(element);
                }
            },
            rules: {
                full_name: { required: true, minlength: 3 },
                email: { required: true, email: true },
                age: { required: true, digits: true,ageRange: true},
                gender: { required: true },
                blood_group: { required: true },
                disease: { minlength: 3 },
                allergic: { minlength: 3 },
                address: { required: true }
            },
            messages: {
                full_name: { required: "Full name is required", minlength: "At least 3 characters" },
                email: { required: "Email is required", email: "Invalid email format" },
                age: { required: "Age is required", digits: "Only numbers allowed", min: "Age must be at least 1" },
                gender: { required: "Gender is required" },
                blood_group: { required: "Blood group is required" },
                disease: { minlength: "At least 3 characters" },
                allergic: { minlength: "At least 3 characters" },
                address: { required: "Address is required" }
            },
            submitHandler: function (form) {
                var formData = new FormData(form);
                tag = '<div class="spinner-border text-light"></div>';
                $("#patient_profile_update").html(tag);
                $.ajax({
                    url: "/admin/patient-profile/update",
                    type: "PUT",
                    data: formData,
                    contentType: false,
                    processData: false,
                    success: function (response) {
                    $("#patient_profile_update").html("Update Profile");
                    $(window).scrollTop(0);
                    msg = response.message;
                    message = `<div id="success-message" class="alert alert-success m-4">${msg}</div>`;
                        $(".parent_wraper").html(message);
                    setTimeout(function() {
                    $("#success-message").fadeOut("slow", function() {
                            $(this).remove();
                        });
                    }, 1000);
                    },
                    error: function (xhr, status, error) {
                        alert("Error updating profile: " + xhr.responseText);
                    },
                });
            }
        });
    }


   $("#profile_picture").change(function () {
        let reader = new FileReader();
        reader.onload = function (e) {
            $("#imagePreview").attr("src", e.target.result).show();
            $("#removeImage").show();
        };
        if (this.files[0]) {
            reader.readAsDataURL(this.files[0]);
        }
    });

    $("#removeImage").click(function () {
        $("#imagePreview").attr("src", "").hide();
        $("#profile_picture").val("");
        $(this).hide();
    });
});


