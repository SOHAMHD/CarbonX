/* =========================
   HERO + HEADER SCROLL EFFECT
========================= */

const heroContent = document.querySelector(".hero-content");
const header = document.querySelector(".header");

window.addEventListener("scroll", () => {

    const scrollPosition = window.scrollY;

    if (heroContent) {
        heroContent.classList.toggle("hero-hidden", scrollPosition > 100);
    }

    if (header) {
        header.classList.toggle("header-scrolled", scrollPosition > 50);
    }

});


/* =========================
   CO2 COUNTER
========================= */

const counterElement = document.getElementById("co2Value");
const counterSection = document.getElementById("counterSection");

let counterStarted = false;

async function fetchCO2() {

    try {

        const response = await fetch("/api/co2");
        const data = await response.json();

        if (counterElement) {
            counterElement.textContent =
                data.value.toLocaleString() + " T";
        }

    } catch (error) {
        console.error("Counter API error:", error);
    }

}

function startCounter() {

    if (counterStarted) return;

    counterStarted = true;

    fetchCO2();
    setInterval(fetchCO2, 2000);

}

/* Start counter when visible */

if (counterSection) {

    const observer = new IntersectionObserver((entries) => {

        entries.forEach(entry => {

            if (entry.isIntersecting) {
                startCounter();
            }

        });

    }, { threshold: 0.5 });

    observer.observe(counterSection);

}


/* =========================
   HAMBURGER MENU
========================= */

function openMenu() {

    const menu = document.getElementById("userMenu");

    if (menu) {
        menu.classList.add("active");
        document.body.style.overflow = "hidden";
    }

}

function closeMenu() {

    const menu = document.getElementById("userMenu");

    if (menu) {
        menu.classList.remove("active");
        document.body.style.overflow = "auto";
    }

}


/* =========================
   TESTIMONIAL SLIDER
========================= */

const track = document.querySelector(".slider-track");

if (track) {

    let cards = document.querySelectorAll(".testimonial-card");

    const cardsToShow = 2;
    let index = 0;

    if (cards.length >= cardsToShow) {

        for (let i = 0; i < cardsToShow; i++) {
            const clone = cards[i].cloneNode(true);
            track.appendChild(clone);
        }

        // FIX 1: Re-query after DOM update is synchronous here, but we defer
        // cardWidth calculation to after layout is painted
        cards = document.querySelectorAll(".testimonial-card");

        // FIX 2: Calculate cardWidth once after layout is ready, not inside slide()
        let cardWidth = 0;

        function getCardWidth() {
            if (cards[0] && cards[0].offsetWidth > 0) {
                cardWidth = cards[0].offsetWidth + 20;
            }
        }

        // Wait for layout to paint before measuring
        requestAnimationFrame(() => {
            getCardWidth();
        });

        function slide() {

            // Fallback: recalculate only if it was 0 (element wasn't ready before)
            if (cardWidth === 0) getCardWidth();
            if (cardWidth === 0) return; // Still not ready, skip tick

            index++;

            track.style.transform =
                `translateX(-${index * cardWidth}px)`;

            if (index >= cards.length - cardsToShow) {

                setTimeout(() => {

                    track.style.transition = "none";

                    index = 0;

                    track.style.transform =
                        `translateX(0px)`;

                    setTimeout(() => {
                        track.style.transition =
                            "transform 0.6s ease";
                    }, 50);

                }, 600);

            }

        }

        setInterval(slide, 3000);

    }

}


/* =========================
   PRICING TOGGLE
========================= */

const monthlyBtn = document.getElementById("monthlyBtn");
const yearlyBtn = document.getElementById("yearlyBtn");
const prices = document.querySelectorAll(".price");

if (monthlyBtn && yearlyBtn && prices.length > 0) {

    monthlyBtn.onclick = () => {

        monthlyBtn.classList.add("active");
        yearlyBtn.classList.remove("active");

        prices.forEach(price => {

            const value = price.dataset.month;

            price.textContent =
                value === "0" ? "Free" : "$" + value;

        });

    };

    yearlyBtn.onclick = () => {

        yearlyBtn.classList.add("active");
        monthlyBtn.classList.remove("active");

        prices.forEach(price => {

            const value = price.dataset.year;

            price.textContent =
                value === "0" ? "Free" : "$" + value;

        });

    };

}


/* =========================
   CART FUNCTIONS
========================= */
function addToCart(productId) {

    fetch("/add_to_cart", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            product_id: productId
        })
    })
        .then(res => res.json())
        .then(data => {

            let addBtn = document.getElementById("add-btn-" + productId);
            let qtyBox = document.getElementById("qty-box-" + productId);
            let qty = document.getElementById("qty-" + productId);

            if (addBtn && qtyBox) {
                addBtn.style.display = "none";
                qtyBox.style.display = "flex";
            }

            if (qty) {
                qty.innerText = data.quantity;
            }

        });
}


function updateCart(productId, change) {

    fetch("/update_cart", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            product_id: productId,
            change: change
        })
    })
        .then(res => res.json())
        .then(data => {

            let qty = document.getElementById("qty-" + productId);
            let addBtn = document.getElementById("add-btn-" + productId);
            let qtyBox = document.getElementById("qty-box-" + productId);

            if (data.quantity <= 0) {

                if (qtyBox && addBtn) {
                    qtyBox.style.display = "none";
                    addBtn.style.display = "block";
                }

                return;
            }

            if (qty) {
                qty.innerText = data.quantity;
            }

        });
}


function updateCart(productId, change) {

    fetch("/update_cart", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            product_id: parseInt(productId),
            change: change
        })
    })
        .then(res => res.json())
        .then(data => {

            let qty = document.getElementById("qty-" + productId);
            let price = document.getElementById("price-" + productId);
            let item = document.getElementById("cart-item-" + productId);

            if (data.quantity <= 0) {

                // CART PAGE CASE
                if (item) {
                    item.remove();
                    checkEmptyCart();
                }

                let addBtn = document.getElementById("add-btn-" + productId);
                let qtyBox = document.getElementById("qty-box-" + productId);

                if (addBtn && qtyBox) {
                    qtyBox.style.display = "none";
                    addBtn.style.display = "block";
                }

                return;
            }

            // UPDATE QTY
            if (qty) qty.innerText = data.quantity;

            // FIX 3: Null check before setting innerText
            if (price) price.innerText = data.total_price;

            updateTotal();

        })
        .catch(err => console.log(err)); // FIX 4: Added missing .catch()

}


function updateCartBadge(count) {

    let badge = document.getElementById("cart-badge");

    if (!badge) return;

    if (count <= 0) {

        badge.style.display = "none";

    } else {

        badge.innerText = count;
        badge.style.display = "flex";

    }

}


function removeItem(productId) {

    fetch("/remove_from_cart", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            product_id: productId
        })
    })
        .then(res => res.json())
        .then(data => {

            let item = document.getElementById("cart-item-" + productId);

            if (item) item.remove();

            checkEmptyCart();
            updateTotal();

        })
        .catch(err => console.log(err)); // FIX 5: Added missing .catch()

}


function checkEmptyCart() {

    let items = document.querySelectorAll(".cart-card");

    if (items.length === 0) {

        document.querySelector(".cart-grid").innerHTML = `
            <div class="empty-cart">
                <div style="font-size:70px;">🛒</div>
                <h2>Your cart is empty</h2>
                <p>Start adding items to continue</p>
                <a href="/store">
                    <button class="shop-btn">Shop Now</button>
                </a>
            </div>
        `;

    }

}


function updateTotal() {

    let prices = document.querySelectorAll("[id^='price-']");
    let total = 0;

    prices.forEach(p => {

        // FIX 6: Strip non-numeric characters (like "$") before parsing
        let raw = p.innerText.replace(/[^0-9.]/g, "");
        let value = parseFloat(raw);

        if (!isNaN(value)) {
            total += value;
        }

    });

    let totalBox = document.getElementById("cart-total");

    if (totalBox) {
        totalBox.innerText = "$ " + total.toFixed(2);
    }

}
function buyNow(productId) {
    fetch("/add_to_cart", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            product_id: productId
        })
    })
        .then(() => {
            window.location.href = "/cart";
        });
}

const searchInput = document.getElementById("searchInput");
const suggestionsBox = document.getElementById("suggestions");

if (searchInput && suggestionsBox) {
    searchInput.addEventListener("keyup", function () {

        const query = searchInput.value.toLowerCase();

        suggestionsBox.innerHTML = "";

        if (query.length === 0) {
            suggestionsBox.style.display = "none";
            return;
        }

        const filtered = productsData.filter(product =>
            product.name.toLowerCase().includes(query) ||
            product.category.toLowerCase().includes(query)
        );

        if (filtered.length === 0) {
            suggestionsBox.style.display = "none";
            return;
        }

        filtered.forEach(product => {

            const div = document.createElement("div");
            div.classList.add("suggestion-item");

            div.innerHTML = `
                <span>${product.name}</span>
                <small>${product.category}</small>
            `;

            div.addEventListener("click", () => {
                window.location.href = `/product/${product.id}`;
            });

            suggestionsBox.appendChild(div);

        });

        suggestionsBox.style.display = "block";

    });
}


(function () {
    var counter = document.getElementById('counterSection');
    var heroEl = document.querySelector('.hero-container');

    if (!counter || !heroEl) return;

    function onScroll() {
        /* heroEl.offsetHeight = full height of the hero section */
        var heroBottom = heroEl.offsetTop + heroEl.offsetHeight;
        var scrolledPast = window.scrollY + window.innerHeight * 0.15 > heroEl.offsetHeight;

        if (scrolledPast) {
            counter.classList.add('co2-hidden');
        } else {
            counter.classList.remove('co2-hidden');
        }
    }

    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll(); // run once on load
}());
