
import html
import logging
import streamlit as st

from chatbot import get_response
from email_notifications import send_order_notification
from database import (
    register_customer,
    authenticate_customer,
    update_customer_name,
    get_all_products,
    get_product_by_id,
    place_order,
    get_customer_orders,
    get_order_items,
    cancel_order,
    create_database,
)

# =========================================
# 1. PAGE CONFIGURATION AND LOGGING
# =========================================

logging.basicConfig(
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger("shopassist")

st.set_page_config(
    page_title="ShopAssist AI",
    page_icon="🛍️",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =========================================
# 1A. DATABASE INITIALISATION
# =========================================

@st.cache_resource(show_spinner="Initialising ShopAssist database...")
def initialise_database():
    """Create database tables and load the demo catalogue once per app process."""
    create_database()
    return True


try:
    initialise_database()
except Exception:
    logger.exception("Database initialisation failed.")
    st.error(
        "ShopAssist could not initialise its database. "
        "Please check the application logs and try again later."
    )
    st.stop()


# =========================================
# 2. CUSTOM PROFESSIONAL CSS
# =========================================

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }

    .stApp {
        background-color: #F5F7FB;
    }

    [data-testid="stSidebar"] {
        background-color: #102A43;
    }

    [data-testid="stSidebar"] * {
        color: white;
    }

    .main-title {
        font-size: 32px;
        font-weight: 800;
        color: #102A43;
    }

    .subtitle {
        color: #64748B;
        font-size: 14px;
    }

    .hero-card {
        background: linear-gradient(120deg, #102A43, #2563EB);
        padding: 30px;
        border-radius: 16px;
        color: white;
        margin-bottom: 24px;
    }

    .hero-card h2 {
        color: white;
        font-size: 27px;
    }

    .hero-card p {
        color: #E2E8F0;
    }

    .section-card {
        background: white;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 22px;
        margin-bottom: 18px;
    }

    .product-card {
        background: white;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 18px;
        min-height: 220px;
        margin-bottom: 12px;
    }

    .product-icon {
        font-size: 38px;
        margin-bottom: 8px;
    }

    .product-name {
        color: #102A43;
        font-size: 17px;
        font-weight: 700;
        min-height: 44px;
    }

    .product-category {
        color: #64748B;
        font-size: 12px;
    }

    .product-price {
        color: #1D4ED8;
        font-size: 22px;
        font-weight: 800;
    }

    div.stButton > button {
        border-radius: 9px;
        font-weight: 600;
        min-height: 42px;
    }

    div[data-testid="stChatMessage"] {
        background: white;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 12px;
        margin-bottom: 12px;
    }

    footer, #MainMenu {
        visibility: hidden;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# =========================================
# 3. SESSION STATE
# =========================================

DEFAULT_SESSION_STATE = {
    "customer": None,
    "messages": [],
    "pending_message": None,
    "shop_search": "",
    "cart": {},
    "last_order_id": None,
    "confirm_cancel_order": None,
}

for key, default_value in DEFAULT_SESSION_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = default_value


# =========================================
# 4. HELPER FUNCTIONS
# =========================================

def get_field(record, field, default=None):
    """Read a value from a dictionary or sqlite3.Row."""
    try:
        return record[field]
    except (KeyError, IndexError, TypeError):
        return default


def safe_html(value):
    """Escape dynamic values before inserting them into HTML."""
    return html.escape(str(value if value is not None else ""), quote=True)


def product_icon(category):
    icons = {
        "Electronics": "🎧",
        "Fashion": "👕",
        "Accessories": "🎒",
        "Home & Living": "🏠",
        "Groceries": "🍵",
    }
    return icons.get(str(category), "🛍️")


def clear_customer_session():
    """Clear customer-specific data when logging out."""
    st.session_state.customer = None
    st.session_state.messages = []
    st.session_state.pending_message = None
    st.session_state.cart = {}
    st.session_state.last_order_id = None
    st.session_state.confirm_cancel_order = None
    st.session_state.shop_search = ""


def display_product(product):
    product_id = get_field(product, "product_id", "N/A")
    name = get_field(product, "name", "Unnamed product")
    category = get_field(product, "category", "Other")
    description = get_field(product, "description", "")
    price = get_field(product, "price", 0)
    stock = get_field(product, "stock", 0)

    try:
        price_text = f"£{float(price):,.2f}"
    except (TypeError, ValueError):
        price_text = "Price unavailable"

    try:
        stock_count = max(0, int(stock))
    except (TypeError, ValueError):
        stock_count = 0

    # Escape all database values used in HTML.
    safe_name = safe_html(name)
    safe_category = safe_html(category)
    safe_product_id = safe_html(product_id)
    safe_description = safe_html(description)

    st.markdown(
        f"""
        <div class="product-card">
            <div class="product-icon">{product_icon(category)}</div>
            <div class="product-name">{safe_name}</div>
            <div class="product-category">{safe_category} · {safe_product_id}</div>
            <div class="product-price">{price_text}</div>
            <div style="color:#64748B;font-size:13px;">{safe_description}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if stock_count > 0:
        st.success(f"In stock: {stock_count}")

        if st.button(
            "➕ Add to Cart",
            key=f"add_{product_id}",
            use_container_width=True,
        ):
            current_quantity = st.session_state.cart.get(product_id, 0)

            if current_quantity + 1 > stock_count:
                st.warning("You cannot add more than the available stock.")
            else:
                st.session_state.cart[product_id] = current_quantity + 1
                st.toast(f"{name} added to your cart.")
                st.rerun()
    else:
        st.warning("Currently out of stock")


# =========================================
# 5. PRODUCT CATALOGUE
# =========================================

def render_shop():
    st.markdown(
        '<div class="main-title">Product Catalogue</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="subtitle">Browse our demo products and find what you need.</div>',
        unsafe_allow_html=True,
    )
    st.write("")

    try:
        all_products = get_all_products()
    except Exception:
        logger.exception("Unable to load products.")
        st.error("Unable to load products at the moment.")
        st.info("Please check the database configuration and try again.")
        return

    if not all_products:
        st.warning(
            "No products were found. Run `python database.py` "
            "to import the demo catalogue."
        )
        return

    categories = sorted({
        str(get_field(product, "category", "Other"))
        for product in all_products
    })

    filter_col1, filter_col2, filter_col3 = st.columns([2, 1, 1])

    with filter_col1:
        search_text = st.text_input(
            "Search products",
            placeholder="Search by product name, description or category...",
            key="catalogue_search",
            max_chars=100,
        ).strip().lower()

    with filter_col2:
        selected_category = st.selectbox(
            "Category",
            ["All categories"] + categories,
        )

    with filter_col3:
        sort_order = st.selectbox(
            "Sort by",
            [
                "Featured",
                "Price: Low to High",
                "Price: High to Low",
                "Name: A to Z",
            ],
        )

    price_values = []

    for product in all_products:
        try:
            price_values.append(float(get_field(product, "price", 0)))
        except (TypeError, ValueError):
            continue

    if price_values:
        lowest_price = min(price_values)
        highest_price = max(price_values)

        price_col1, price_col2 = st.columns(2)

        with price_col1:
            min_price = st.number_input(
                "Minimum price (£)",
                min_value=0.0,
                max_value=float(max(highest_price, 0)),
                value=float(lowest_price),
                step=1.0,
            )

        with price_col2:
            max_price = st.number_input(
                "Maximum price (£)",
                min_value=0.0,
                max_value=float(max(highest_price, 0)),
                value=float(highest_price),
                step=1.0,
            )
    else:
        min_price, max_price = 0.0, float("inf")

    filtered_products = []

    for product in all_products:
        name = str(get_field(product, "name", "")).lower()
        category = str(get_field(product, "category", "Other"))
        description = str(get_field(product, "description", "")).lower()
        product_id = str(get_field(product, "product_id", "")).lower()

        try:
            price = float(get_field(product, "price", 0))
        except (TypeError, ValueError):
            price = 0.0

        matches_search = (
            not search_text
            or search_text in name
            or search_text in category.lower()
            or search_text in description
            or search_text in product_id
        )

        matches_category = (
            selected_category == "All categories"
            or category == selected_category
        )

        matches_price = min_price <= price <= max_price

        if matches_search and matches_category and matches_price:
            filtered_products.append(product)

    if sort_order == "Price: Low to High":
        filtered_products.sort(
            key=lambda p: float(get_field(p, "price", 0) or 0)
        )
    elif sort_order == "Price: High to Low":
        filtered_products.sort(
            key=lambda p: float(get_field(p, "price", 0) or 0),
            reverse=True,
        )
    elif sort_order == "Name: A to Z":
        filtered_products.sort(
            key=lambda p: str(get_field(p, "name", "")).lower()
        )

    st.caption(
        f"Showing {len(filtered_products)} of {len(all_products)} products"
    )

    if not filtered_products:
        st.info(
            "No products match your search and filters. "
            "Try changing your search or price range."
        )
        return

    for start in range(0, len(filtered_products), 3):
        row_products = filtered_products[start:start + 3]
        columns = st.columns(3)

        for column, product in zip(columns, row_products):
            with column:
                display_product(product)


# =========================================
# 6. SHOPPING CART AND CHECKOUT
# =========================================

def render_cart(customer):
    st.markdown(
        '<div class="main-title">Shopping Cart</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="subtitle">Review your products and quantities before checkout.</div>',
        unsafe_allow_html=True,
    )
    st.write("")

    cart = st.session_state.cart

    if not cart:
        if st.session_state.last_order_id:
            st.success(
                "Your latest demo order was placed successfully. "
                f"Order reference: {st.session_state.last_order_id}"
            )

        st.info("Your cart is empty. Visit Shop Products to add items.")
        return

    cart_rows = []
    subtotal = 0.0
    invalid_items = []

    for product_id, quantity in list(cart.items()):
        try:
            product = get_product_by_id(product_id)

            if product is None:
                invalid_items.append(product_id)
                continue

            stock = int(product["stock"])
            price = float(product["price"])
            quantity = int(quantity)

            if quantity > stock:
                quantity = stock
                st.session_state.cart[product_id] = stock

            if quantity <= 0 or stock <= 0:
                invalid_items.append(product_id)
                continue

            line_total = price * quantity
            subtotal += line_total
            cart_rows.append((product, quantity, price, line_total))

        except (KeyError, TypeError, ValueError):
            logger.exception("Invalid cart item encountered.")
            invalid_items.append(product_id)

    for product_id in invalid_items:
        st.session_state.cart.pop(product_id, None)

    if not cart_rows:
        st.warning(
            "Your cart items are no longer available. "
            "Please return to the catalogue."
        )
        return

    for product, quantity, price, line_total in cart_rows:
        product_id = product["product_id"]
        item_col, quantity_col, total_col = st.columns([4, 2, 2])

        with item_col:
            st.markdown(f"**{safe_html(product['name'])}**")
            st.caption(
                f"{product_id} · £{price:.2f} each · "
                f"Available: {product['stock']}"
            )

        with quantity_col:
            st.write("Quantity")
            minus_col, count_col, plus_col = st.columns([1, 1, 1])

            with minus_col:
                if st.button("−", key=f"minus_{product_id}"):
                    if quantity <= 1:
                        st.session_state.cart.pop(product_id, None)
                    else:
                        st.session_state.cart[product_id] = quantity - 1
                    st.rerun()

            with count_col:
                st.markdown(f"**{quantity}**")

            with plus_col:
                if st.button("+", key=f"plus_{product_id}"):
                    if quantity >= int(product["stock"]):
                        st.warning("Maximum available stock reached.")
                    else:
                        st.session_state.cart[product_id] = quantity + 1
                        st.rerun()

        with total_col:
            st.write("Line total")
            st.markdown(f"**£{line_total:.2f}**")

            if st.button("Remove", key=f"remove_{product_id}"):
                st.session_state.cart.pop(product_id, None)
                st.rerun()

        st.divider()

    st.markdown("### Order Summary")
    summary_col1, summary_col2 = st.columns([2, 1])

    with summary_col1:
        st.write(
            f"Items: {sum(quantity for _, quantity, _, _ in cart_rows)}"
        )

    with summary_col2:
        st.markdown(f"### £{subtotal:.2f}")

    st.caption(
        "Demonstration checkout only. No payment will be collected."
    )

    if st.button(
        "Confirm Demo Order",
        type="primary",
        use_container_width=True,
        key="confirm_demo_order",
    ):
        order_items = [
            {
                "product_id": product["product_id"],
                "quantity": quantity,
            }
            for product, quantity, _, _ in cart_rows
        ]

        try:
            success, message, order_id = place_order(
                customer["customer_name"],
                customer["email"],
                order_items,
            )

            if success:
                st.session_state.cart = {}
                st.session_state.last_order_id = order_id

                st.success(message)

                try:
                    email_sent, email_message = send_order_notification(
                        customer["email"],
                        order_id,
                        "Placed",
                    )

                    if email_sent:
                        st.success(email_message)
                    else:
                        st.info(
                            "Order saved successfully. " + email_message
                        )

                except Exception:
                    logger.exception("Order confirmation email failed.")
                    st.info(
                        "Your order was saved, but the confirmation "
                        "email could not be sent."
                    )

                st.rerun()

            else:
                st.error(message)

        except Exception:
            logger.exception("Checkout failed.")
            st.error(
                "We could not complete your order. "
                "Please review your cart and try again."
            )

    if st.session_state.last_order_id:
        st.success(
            f"Your latest order reference is "
            f"{st.session_state.last_order_id}."
        )


# =========================================
# 7. ORDER PROGRESS
# =========================================

def render_order_progress(status):
    """Display a customer-facing order progress timeline."""
    stages = [
        "Placed",
        "Confirmed",
        "Processing",
        "Shipped",
        "Delivered",
    ]

    normalized = str(status).strip().lower()

    if normalized == "cancelled":
        st.error("Order cancelled")
        st.caption(
            "This order was cancelled and its eligible stock was returned."
        )
        return

    current_index = next(
        (
            index for index, stage in enumerate(stages)
            if stage.lower() == normalized
        ),
        0,
    )

    st.markdown("**Order progress**")
    progress_value = (current_index + 1) / len(stages)
    st.progress(progress_value)

    cols = st.columns(len(stages))

    for index, (column, stage) in enumerate(zip(cols, stages)):
        with column:
            if index < current_index:
                st.markdown(f"✅ **{stage}**")
            elif index == current_index:
                st.markdown(f"🔵 **{stage}**")
                st.caption("Current status")
            else:
                st.markdown(f"○ {stage}")
                st.caption("Pending")


# =========================================
# 8. ORDER HISTORY AND CANCELLATION
# =========================================

def render_order_history(customer):
    st.markdown("### My Orders")

    try:
        orders = get_customer_orders(customer["email"])
    except Exception:
        logger.exception("Unable to load customer orders.")
        st.error("Unable to load your orders at the moment.")
        return

    if not orders:
        st.info("You have not placed any orders yet.")
        return

    for order in orders:
        order_id = order["order_id"]
        order_status = str(order["status"]).strip().lower()

        with st.expander(
            f"{order_id} · {order['status']} · {order['product']}"
        ):
            render_order_progress(order["status"])

            st.write(
                f"**Estimated delivery:** {order['estimated_delivery']}"
            )

            try:
                items = get_order_items(order_id)
            except Exception:
                logger.exception("Unable to load order items.")
                items = []

            if items:
                st.markdown("**Items in this order**")

                for item in items:
                    st.write(
                        f"- {safe_html(item['product_name'])} "
                        f"× {item['quantity']} "
                        f"— £{float(item['line_total']):.2f}"
                    )

            pending_cancel = st.session_state.get(
                "confirm_cancel_order"
            )

            if order_status == "placed":
                if pending_cancel == order_id:
                    st.warning(
                        f"Are you sure you want to cancel order {order_id}? "
                        "This action cannot be undone."
                    )

                    confirm_col, keep_col = st.columns(2)

                    with confirm_col:
                        if st.button(
                            "Yes, cancel order",
                            type="primary",
                            key=f"confirm_cancel_{order_id}",
                            use_container_width=True,
                        ):
                            try:
                                success, message = cancel_order(
                                    order_id,
                                    customer["email"],
                                )

                                st.session_state.confirm_cancel_order = None

                                if success:
                                    st.success(message)

                                    try:
                                        email_sent, email_message = (
                                            send_order_notification(
                                                customer["email"],
                                                order_id,
                                                "Cancelled",
                                            )
                                        )

                                        if email_sent:
                                            st.success(email_message)
                                        else:
                                            st.info(email_message)

                                    except Exception:
                                        logger.exception(
                                            "Cancellation email failed."
                                        )
                                        st.info(
                                            "The order was cancelled, "
                                            "but the email notification "
                                            "could not be sent."
                                        )

                                else:
                                    st.error(message)

                            except Exception:
                                logger.exception(
                                    "Order cancellation failed."
                                )
                                st.error(
                                    "We could not cancel this order. "
                                    "Please try again."
                                )

                            st.rerun()

                    with keep_col:
                        if st.button(
                            "Keep this order",
                            key=f"keep_order_{order_id}",
                            use_container_width=True,
                        ):
                            st.session_state.confirm_cancel_order = None
                            st.rerun()

                else:
                    if st.button(
                        "Cancel Order",
                        key=f"cancel_order_{order_id}",
                    ):
                        st.session_state.confirm_cancel_order = order_id
                        st.rerun()

            elif order_status == "cancelled":
                st.info(
                    "This order has been cancelled. "
                    "Its product stock has been restored."
                )

            else:
                st.caption(
                    "Cancellation is unavailable because this order "
                    "is no longer in the placed stage."
                )


# =========================================
# 9. LOGIN AND REGISTRATION
# =========================================

if st.session_state.customer is None:

    st.markdown(
        """
        <div style="text-align:center; padding:35px 0 15px;">
            <div style="font-size:48px;">🛍️</div>
            <div class="main-title">ShopAssist AI</div>
            <div class="subtitle">
                Your intelligent shopping support assistant
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, center, right = st.columns([1, 2, 1])

    with center:
        st.markdown(
            """
            <div class="section-card">
                <h3 style="color:#102A43; text-align:center;">
                    Welcome to ShopAssist
                </h3>
                <p style="color:#64748B; text-align:center;">
                    Sign in or create an account to continue.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        login_tab, register_tab = st.tabs(
            ["🔐 Login", "👤 Create Account"]
        )

        with login_tab:
            st.subheader("Welcome Back!")

            with st.form("login_form"):
                email = st.text_input(
                    "Email Address",
                    placeholder="example@email.com",
                    max_chars=254,
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    max_chars=128,
                )

                login_button = st.form_submit_button(
                    "Login to ShopAssist",
                    use_container_width=True,
                )

                if login_button:
                    if not email.strip() or not password:
                        st.error(
                            "Please enter your email and password."
                        )
                    else:
                        try:
                            customer = authenticate_customer(
                                email.strip(),
                                password,
                            )

                            if customer:
                                st.session_state.customer = customer
                                st.session_state.messages = []
                                st.session_state.pending_message = None
                                st.session_state.cart = {}
                                st.session_state.last_order_id = None
                                st.success("Login successful!")
                                st.rerun()
                            else:
                                st.error("Invalid email or password.")

                        except Exception:
                            logger.exception("Customer login failed.")
                            st.error(
                                "Unable to sign in at the moment. "
                                "Please try again."
                            )

        with register_tab:
            st.subheader("Create Your Account")

            with st.form("registration_form"):
                customer_name = st.text_input(
                    "Full Name",
                    placeholder="Enter your full name",
                    max_chars=80,
                )

                new_email = st.text_input(
                    "Email Address",
                    placeholder="example@email.com",
                    max_chars=254,
                )

                new_password = st.text_input(
                    "Create Password",
                    type="password",
                    max_chars=128,
                )

                confirm_password = st.text_input(
                    "Confirm Password",
                    type="password",
                    max_chars=128,
                )

                register_button = st.form_submit_button(
                    "Create Account",
                    use_container_width=True,
                )

                if register_button:
                    if (
                        not customer_name.strip()
                        or not new_email.strip()
                        or not new_password
                    ):
                        st.error("Please complete all fields.")

                    elif new_password != confirm_password:
                        st.error("Passwords do not match.")

                    else:
                        try:
                            success, result = register_customer(
                                customer_name.strip(),
                                new_email.strip(),
                                new_password,
                            )

                            if success:
                                st.success(result)
                                st.info(
                                    "Please sign in using the Login tab."
                                )
                            else:
                                st.error(result)

                        except Exception:
                            logger.exception(
                                "Customer registration failed."
                            )
                            st.error(
                                "Unable to create your account. "
                                "Please check your details and try again."
                            )


# =========================================
# 10. CUSTOMER DASHBOARD
# =========================================

else:
    customer = st.session_state.customer

    # -------------------------------------
    # SIDEBAR
    # -------------------------------------

    with st.sidebar:
        st.markdown(
            """
            <div style="text-align:center; padding:20px 5px;">
                <div style="font-size:40px;">🛍️</div>
                <h2 style="color:white;">ShopAssist AI</h2>
                <p style="color:#CBD5E1; font-size:12px;">
                    CUSTOMER SUPPORT PLATFORM
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.divider()
        st.markdown("### 👤 Customer Account")

        st.write(
            f"Welcome, {customer['customer_name']}!"
        )
        st.caption(customer["email"])

        cart_count = sum(st.session_state.cart.values())
        st.caption(f"🛒 Cart items: {cart_count}")

        st.divider()

        with st.expander("👤 My Profile"):
            st.text_input(
                "Registered Email",
                value=customer["email"],
                disabled=True,
            )

            with st.form("profile_form"):
                updated_name = st.text_input(
                    "Customer Name",
                    value=customer["customer_name"],
                    max_chars=80,
                )

                save_profile = st.form_submit_button(
                    "Save Changes",
                    use_container_width=True,
                )

                if save_profile:
                    try:
                        success, result = update_customer_name(
                            customer["customer_id"],
                            updated_name.strip(),
                        )

                        if success:
                            st.session_state.customer[
                                "customer_name"
                            ] = updated_name.strip()

                            st.success(result)
                            st.rerun()
                        else:
                            st.error(result)

                    except Exception:
                        logger.exception(
                            "Customer profile update failed."
                        )
                        st.error(
                            "Unable to update your profile. "
                            "Please try again."
                        )

        st.divider()
        st.markdown("### ⚙️ Chat Settings")

        if st.button(
            "🗑️ Clear Chat",
            use_container_width=True,
        ):
            st.session_state.messages = []
            st.session_state.pending_message = None
            st.rerun()

        if st.button(
            "🚪 Logout",
            use_container_width=True,
        ):
            clear_customer_session()
            st.rerun()

        st.divider()
        st.caption("ShopAssist AI | Customer Portal")

    # -------------------------------------
    # DASHBOARD HEADING
    # -------------------------------------

    st.markdown(
        '<div class="main-title">Customer Dashboard</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="subtitle">Your personal shopping and customer support centre</div>',
        unsafe_allow_html=True,
    )

    st.write("")

    safe_customer_name = safe_html(customer["customer_name"])

    st.markdown(
        f"""
        <div class="hero-card">
            <h2>Hello, {safe_customer_name}! 👋</h2>
            <p>
                Welcome to ShopAssist AI. Browse our product catalogue or ask
                questions about orders, delivery, returns, refunds and cancellations.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    shop_tab, cart_tab, support_tab, orders_tab = st.tabs(
        [
            "🛍️ Shop Products",
            "🛒 Shopping Cart",
            "💬 Customer Support",
            "📋 My Orders",
        ]
    )

    # -------------------------------------
    # SHOP PRODUCTS TAB
    # -------------------------------------

    with shop_tab:
        render_shop()

    # -------------------------------------
    # SHOPPING CART TAB
    # -------------------------------------

    with cart_tab:
        render_cart(customer)

    # -------------------------------------
    # MY ORDERS TAB
    # -------------------------------------

    with orders_tab:
        render_order_history(customer)

    # -------------------------------------
    # CUSTOMER SUPPORT TAB
    # -------------------------------------

    with support_tab:
        st.markdown("### How can we help you today?")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            if st.button(
                "📦 Order Tracking",
                use_container_width=True,
            ):
                st.session_state.pending_message = (
                    "I want to track my order."
                )
                st.rerun()

        with col2:
            if st.button(
                "🚚 Delivery",
                use_container_width=True,
            ):
                st.session_state.pending_message = (
                    "Tell me about delivery."
                )
                st.rerun()

        with col3:
            if st.button(
                "↩️ Returns",
                use_container_width=True,
            ):
                st.session_state.pending_message = (
                    "What is your return policy?"
                )
                st.rerun()

        with col4:
            if st.button(
                "💳 Refunds",
                use_container_width=True,
            ):
                st.session_state.pending_message = (
                    "Tell me about refunds."
                )
                st.rerun()

        st.divider()
        st.markdown("### 💬 ShopAssist Chat")

        st.caption(
            "Ask your shopping questions below. "
            "Our assistant is ready to help."
        )

        if not st.session_state.messages:
            with st.chat_message(
                "assistant",
                avatar="🛍️",
            ):
                st.markdown(
                    f"""
                    Hello **{customer['customer_name']}**! 👋

                    Welcome to ShopAssist.

                    I can help you with:
                    - Order tracking
                    - Delivery information
                    - Product returns
                    - Refund information
                    - Order cancellations

                    How can I help you today?
                    """
                )

        # Display chat history.
        for message in st.session_state.messages:
            avatar = (
                "🛍️"
                if message["role"] == "assistant"
                else "👤"
            )

            with st.chat_message(
                message["role"],
                avatar=avatar,
            ):
                st.markdown(message["content"])

        # Get a message from the customer.
        customer_message = st.chat_input(
            "Type your shopping question here..."
        )

        # Quick-support button messages.
        if st.session_state.pending_message:
            customer_message = st.session_state.pending_message
            st.session_state.pending_message = None

        if customer_message:
            customer_message = customer_message.strip()

            if not customer_message:
                st.warning("Please enter a message.")
            elif len(customer_message) > 1000:
                st.warning(
                    "Your message is too long. "
                    "Please keep it under 1,000 characters."
                )
            else:
                st.session_state.messages.append(
                    {
                        "role": "user",
                        "content": customer_message,
                    }
                )

                with st.spinner(
                    "ShopAssist is preparing your answer..."
                ):
                    try:
                        answer = get_response(
                            customer_message,
                            st.session_state.messages[:-1],
                        )

                        if not isinstance(answer, str) or not answer.strip():
                            answer = (
                                "Sorry, I could not prepare an answer. "
                                "Please try asking in a different way."
                            )

                    except Exception:
                        logger.exception(
                            "Chatbot request failed."
                        )

                        answer = (
                            "Sorry, something went wrong while "
                            "processing your request. Please try again."
                        )

                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": answer,
                    }
                )

                st.rerun()
