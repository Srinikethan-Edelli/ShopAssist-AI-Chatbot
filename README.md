
# ShopAssist AI – E-commerce Chatbot

An AI-powered e-commerce customer support application built using Python, Streamlit and a locally hosted Ollama language model.

## Project Overview

ShopAssist AI is an interactive e-commerce application designed to simplify online shopping and customer support. Customers can browse products, manage their shopping carts, place demo orders and communicate with an AI-powered chatbot.

## Features

### Customer Features
- Customer registration and login
- Customer profile management
- Product catalogue and search
- Category and price filtering
- Shopping cart management
- Demo checkout and order placement
- Order history and tracking
- Order cancellation
- Stock restoration after cancellation

### AI Chatbot
- Product recommendations based on budget
- Product comparisons
- Product availability information
- Order tracking with customer verification
- Cancellation guidance
- Return policy information
- Context-aware customer support

### Admin Dashboard
- Admin authentication
- Dashboard overview
- Order management
- Product management
- Customer information
- Sales analytics
- CSV report exports
- Order status management

### Email Notifications
- Order confirmation emails
- Order cancellation emails
- SMTP email integration

## Technologies Used

- Python
- Streamlit
- Pandas
- SQLite
- Ollama
- Llama 3.2 (3B)
- JSON
- Git and GitHub

## Project Structure

```text
ShopAssist-AI-Chatbot/
│
├── app.py
├── admin.py
├── chatbot.py
├── database.py
├── email_notifications.py
├── requirements.txt
├── .gitignore
│
├── knowledge_base/
│   ├── faq.json
│   ├── orders.json
│   └── products.json
│
└── prompts/
    └── system_prompt.txt
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/Srinikethan-Edelli/ShopAssist-AI-Chatbot.git
cd ShopAssist-AI-Chatbot
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

### 3. Activate the environment

Windows CMD:

```cmd
venv\Scripts\activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Install Ollama

Download Ollama from:

https://ollama.com/

Pull the model:

```bash
ollama pull llama3.2:3b
```

Make sure Ollama is running locally.

### 6. Run the customer application

```bash
streamlit run app.py
```

### 7. Run the admin dashboard

Open another terminal, activate the virtual environment and run:

```bash
streamlit run admin.py
```

## Configuration

Configure the following environment variables before using the related features:

- `SHOPASSIST_ADMIN_USER`
- `SHOPASSIST_ADMIN_PASSWORD`
- `SHOPASSIST_SMTP_HOST`
- `SHOPASSIST_SMTP_PORT`
- `SHOPASSIST_SMTP_USER`
- `SHOPASSIST_SMTP_PASSWORD`
- `SHOPASSIST_FROM_EMAIL`

Never commit passwords, email credentials, API keys or private configuration files to GitHub.

## Important Notes

- The application currently uses a local SQLite database.
- The AI chatbot currently connects to a locally running Ollama service.
- Checkout is a demonstration workflow, not a live payment gateway.
- Cloud deployment requires additional configuration for AI access and persistent database storage.

## Future Improvements

- Cloud deployment
- Persistent cloud database
- Cloud-compatible AI inference
- Payment gateway integration
- Improved mobile responsiveness

## Author

ShopAssist AI – E-commerce Chatbot Project

GitHub: https://github.com/Srinikethan-Edelli/ShopAssist-AI-Chatbot
