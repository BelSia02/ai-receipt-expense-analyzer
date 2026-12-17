
function addItem() {
    const container = document.getElementById("items-container");

    const row = document.createElement("div");
    row.className = "item-row";

    row.innerHTML = `
        <input name="item_name" placeholder="Item name" required>
        <input name="quantity" type="number"
               value="1" min="0.01" step="0.01" required>
        <input name="unit_price" type="number"
               placeholder="Unit price" min="0"
               step="0.01" required>
        <select name="category">
            <option>Other</option>
            <option>Food</option>
            <option>Transport</option>
            <option>Shopping</option>
            <option>Entertainment</option>
            <option>Utilities</option>
        </select>
        <input name="description" placeholder="Description">
        <button type="button" class="remove-item"
                onclick="removeItem(this)">Remove</button>
    `;

    container.appendChild(row);
    updateReceiptTotal();
}

function removeItem(button) {
    const container = document.getElementById("items-container");

    if (container.children.length > 1) {
        button.closest(".item-row").remove();
    }
    updateReceiptTotal();
}

function updateReceiptTotal() {
    const quantityInputs = document.querySelectorAll(
        'input[name="quantity"]'
    );

    const priceInputs = document.querySelectorAll(
        'input[name="unit_price"]'
    );

    let itemsTotal = 0;

    for (let i = 0; i < quantityInputs.length; i++) {
        const quantity = parseFloat(quantityInputs[i].value) || 0;
        const price = parseFloat(priceInputs[i].value) || 0;

        itemsTotal += quantity * price;
    }

    itemsTotal = Math.round(itemsTotal * 100) / 100;

    document.getElementById("calculated-total").textContent =
        itemsTotal.toFixed(2);

    const detectedText = document.getElementById("detected-total")
        .textContent.trim();

    const check = document.getElementById("total-check");

    const detectedTotal = parseFloat(detectedText);

    if (Number.isNaN(detectedTotal)) {
        check.textContent = "Receipt total was not detected.";
    } else if (Math.abs(itemsTotal - detectedTotal) < 0.01) {
        check.textContent = "Totals match.";
    } else {
        check.textContent =
            "Difference: " +
            Math.abs(itemsTotal - detectedTotal).toFixed(2);
    }
}

document.addEventListener("input", function (event) {
    if (
        event.target.name === "quantity" ||
        event.target.name === "unit_price"
    ) {
        updateReceiptTotal();
    }
});

document.addEventListener("DOMContentLoaded", function () {
    updateReceiptTotal();
});