import { formatTimestamp } from "./helper.js";

let offset = 0;
const limit = 5;
let hasMore = true;
let isLoading = false;
let notificationsLoaded = false;
let redirect_url = null

$(document).ready(function () {


    function fetchNotifications(loadMore = false) {
        if (isLoading || !hasMore) return;
        isLoading = true;

        $.ajax({
            url: "/admin/notifications",
            type: "GET",
            data: { limit: limit, offset: offset },
            dataType: "json",
            success: function (data) {
                if (loadMore) {
                    appendNotifications(data.results);
                } else {
                    updateNotificationDropdown(data.results);
                }

                if (data.results.length < limit) {
                    hasMore = false;
                } else {
                    offset += limit;
                }
            },
            error: function (xhr, status, error) {
                console.error("Error fetching notifications:", error);
            },
            complete: function () {
                isLoading = false;
            }
        });
    }

    function updateNotificationDropdown(notifications) {
        let dropdownMenu = $(".notification-list");
        dropdownMenu.empty();
        appendNotifications(notifications);
    }

    function appendNotifications(notifications) {
        let dropdownMenu = $(".notification-list");

        if (notifications.length === 0 && offset === 0) {
            dropdownMenu.append('<a class="dropdown-item text-center small text-gray-500" href="#">No new notifications</a>');
            return;
        }

        notifications.forEach(notification => {
            let formattedDate = formatTimestamp(notification.created_at);
            if (notification.target_type === 'dispute_appointment'){
                redirect_url = "/admin/dispute"
            }
            else{
                redirect_url = "#"
            }
            let notificationItem = `
                <a class="dropdown-item d-flex align-items-center" href=${redirect_url}>
                    <div>
                        <div class="small text-gray-500">${formattedDate}</div>
                        <span class="font-weight-bold">${notification.title}</span>
                        <div>${notification.message}</div>
                    </div>
                </a>
            `;
            dropdownMenu.append(notificationItem);
        });
    }




    $(".notification-list").on("scroll", function () {
        if ($(this).scrollTop() + $(this).innerHeight() >= this.scrollHeight - 10) {
            fetchNotifications(true);
        }
    });

    $(document).click(function (event) {
        if (!$(event.target).closest('.alertDropdown, .notification-list').length) {
            $("#alertsDropdown").dropdown('hide');
            notificationsLoaded = false;
        }
    });



    $(document).on('show.bs.dropdown', ".alertsDropdown", function () {

        if (!notificationsLoaded) {
            $(".notification-count").addClass('hide').text('');
            offset = 0;
            hasMore = true;
            fetchNotifications();
            notificationsLoaded = true;
        }
    });



});



