function formatTimestamp(timestamp) {
    let date = new Date(timestamp * 1000);
    let localTime = new Date(date.getTime() - date.getTimezoneOffset() * 60000);

    const day = localTime.getDate().toString().padStart(2, '0');
    const month = (localTime.getMonth() + 1).toString().padStart(2, '0');
    const year = localTime.getFullYear();

    let hours = localTime.getHours();
    const minutes = localTime.getMinutes().toString().padStart(2, '0');
    const ampm = hours >= 12 ? 'PM' : 'AM';
    hours = hours % 12 || 12;
    hours = hours.toString().padStart(2, '0');

    return `${day}-${month}-${year} ${hours}:${minutes} ${ampm}`;
}


function setNotificationCount(count) {
    const notificationCountElement = $('.notification-count');

    if (count > 0) {
        if (notificationCountElement.hasClass('hide')) {
            notificationCountElement.removeClass('hide');
        }
        notificationCountElement.text(`${count}+`);
    } else {
        notificationCountElement.text('');
        if (!notificationCountElement.hasClass('hide')) {
            notificationCountElement.addClass('hide');
        }
    }
}

function getFormattedDate(timestamp = null) {
    const messageDate = timestamp ? new Date(timestamp * 1000) : new Date();
    return messageDate.toLocaleString("en-GB", {
        month: "2-digit",
        day: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        hour12: true,
    }).replace(/\//g, "-")
    .replace(",", "");
  }


function formatNumber(num) {
    return Number(num).toLocaleString(); 
}  

export { formatTimestamp, setNotificationCount, getFormattedDate, formatNumber };

