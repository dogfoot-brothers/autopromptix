# AutoPromptix - Open Source Competition Submission

## 🏆 Project Overview

AutoPromptix is an AI-powered automated prompt testing and optimization platform that helps developers create better AI prompts through intelligent analysis, optimization, and real-time feedback.

## 🌟 Key Innovations

### 1. **AI-Powered Prompt Optimization**
- Automatically analyzes user requests and generates optimized prompt variations
- Uses multi-metric evaluation to score and select the best prompts
- Provides real-time streaming updates during optimization

### 2. **Unified Architecture**
- Combines traditional decorator-based testing with modern AI capabilities
- Single API that serves both REST endpoints and WebSocket connections
- Clean layered architecture for easy extensibility

### 3. **Smart Evaluation System**
- Multiple evaluation metrics: cosine similarity, ROUGE-L, keyword coverage
- Customizable evaluation weights for different use cases
- Automatic penalty for excluded keywords

### 4. **Developer-Friendly Design**
- Simple decorator syntax for prompt testing
- Real-time WebSocket streaming for live feedback
- Mock LLM provider for testing without API keys

## 📊 Technical Highlights

### Architecture
```
├── autopromptix/                # The Python package
│   ├── core/                    # Business logic
│   │   ├── test_runner.py       # Test and improve loop
│   │   ├── prompt_optimizer.py  # AI optimization engine
│   │   ├── scorer.py            # Evaluation metrics
│   │   └── llm_integration.py   # Multi-provider support
│   ├── api/                     # Unified API: Flask + Socket.IO
│   └── cli.py                   # The autopromptix command
└── dashboard/frontend/          # Web interface
```

### Key Features
- **Multi-LLM Support**: OpenAI, Anthropic, Gemini, LangChain chat models, and a mock for trying things out
- **Real-time Streaming**: WebSocket support for live updates
- **Async Operations**: Efficient handling of AI operations
- **Extensible Scoring**: Easy to add new evaluation metrics

### Performance
- Asynchronous architecture for better scalability
- Efficient mutation generation (typically < 5 variations)
- Fast evaluation using optimized text processing libraries
- Session management for concurrent optimizations

## 🚀 Getting Started

```bash
# Install, in a checkout
pip install -e ".[ai]"

# Set up environment
echo "OPENAI_API_KEY=your_key_here" > .env

# Build the dashboard once
npm --prefix dashboard/frontend ci
npm --prefix dashboard/frontend run build

# Run the platform: dashboard on http://localhost:8001, API on http://localhost:8000
autopromptix serve --load examples/unified_example.py
```

## 💡 Use Cases

1. **API Documentation**: Optimize prompts for generating clear technical docs
2. **Customer Service**: Create better prompts for support responses
3. **Content Creation**: Improve prompts for marketing and creative content
4. **Code Generation**: Optimize prompts for better code outputs

## 🔧 Example Usage

```python
import requests
import socketio

# REST API
response = requests.post("http://localhost:8000/api/prompt-optimization/optimize", json={
    "user_input": "Write a project plan",
    "expected_output": "Detailed plan with timeline",
    "product_name": "ProjectManager",
    "exclude_keywords": ["maybe", "perhaps"]
})

# Live progress over Socket.IO
sio = socketio.Client()
sio.on("optimization_update", lambda update: print(update["data"]["message"]))
sio.on("optimization_complete", lambda data: sio.disconnect())
sio.connect("http://localhost:8000")
sio.emit("start_optimization", {"user_input": "Write a project plan"})
sio.wait()
```

## 📈 Impact

- **Measured Prompt Quality**: Every new prompt is compared with the current one on the same test cases
- **Time Savings**: Prompts are tried and scored automatically
- **Better Consistency**: Ensures prompts follow organizational guidelines
- **Learning Tool**: Helps developers understand what makes prompts effective

## 🤝 Community Benefits

- **Open Source**: Apache 2.0 license for maximum flexibility
- **Extensible**: Easy to add new providers, metrics, and features
- **Well-Documented**: Comprehensive docs and examples
- **No Lock-in**: Works with multiple LLM providers

## 🏗️ Future Roadmap

- [x] Prompt version control and history
- [x] Team collaboration features
- [x] Advanced analytics dashboard
- [x] Plugin system for custom evaluators
- [x] Batch optimization for multiple prompts

## 📚 Resources

- [README](README.md) - Overview and list of all documents
- [Getting started](docs/GETTING_STARTED.md) - From installation to a first measured improvement
- [Examples](examples/README.md) - Code examples and demos
- [API reference](docs/API.md) - REST, Socket.IO, webhooks and GraphQL

---

**AutoPromptix** - Making AI prompts better, one optimization at a time. 🚀

