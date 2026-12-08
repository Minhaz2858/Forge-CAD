# Research Analysis --- Supplied AI-Agent Sources

## 1. Scope

The supplied list is primarily IBM Think explainers/tutorials, plus
NVIDIA and Microsoft Research. These sources explain agent concepts and
example implementations; they are not automotive CAD standards or proof
that an LLM can certify engineering designs.

## 2. Foundations and capabilities

-   **Agentic workflows** ---
    https://www.ibm.com/think/topics/agentic-workflows\
    Multistep processes using reasoning, planning and tools. Forge
    implication: CAD tasks are persisted workflows, not single answers.
-   **Perception** ---
    https://www.ibm.com/think/topics/ai-agent-perception\
    Agents gather and interpret environmental data. Forge implication:
    inspect live Fusion document, assembly and selection state.
-   **Planning** --- https://www.ibm.com/think/topics/ai-agent-planning\
    Plans sequence actions toward a goal. Forge implication: structured
    CAD plan before writes.
-   **Learning** --- https://www.ibm.com/think/topics/ai-agent-learning\
    Improvement through interaction/data/optimization. Forge
    implication: collect outcomes and feedback first; training later.
-   **Memory** --- https://www.ibm.com/think/topics/ai-agent-memory\
    Store and recall experiences. Forge implication: separate
    conversation, project, organization and execution memory.
-   **Reasoning** ---
    https://www.ibm.com/think/topics/agentic-reasoning\
    Decision-making uses perception, memory, planning, tools and RAG.
    Forge implication: ground decisions in structured CAD facts and
    project evidence.
-   **Communication** ---
    https://www.ibm.com/think/topics/ai-agent-communication\
    Agents communicate with humans, systems and other agents. Forge
    implication: human-agent and connector communication first;
    agent-to-agent later.
-   **Tool calling** --- https://www.ibm.com/think/topics/tool-calling\
    LLMs access APIs and external functions. Forge implication: typed,
    allowlisted CAD tools; authorization outside the LLM.

## 3. Architecture and orchestration

-   **Agentic architecture** ---
    https://www.ibm.com/think/topics/agentic-architecture\
    Defines components and workflows for agent systems. Forge: separate
    reasoning, state, tools, execution and governance.
-   **Orchestration** ---
    https://www.ibm.com/think/topics/ai-agent-orchestration\
    Coordinates specialized agents/work. Forge: one LangGraph
    orchestrator with specialist nodes/tools first.
-   **Agent control plane** ---
    https://www.ibm.com/think/topics/agent-control-plane\
    Centralized deployment, monitoring and governance. Forge: central
    policy, agent/tool inventory and audit.

## 4. Reasoning patterns

-   **ReAct** --- https://www.ibm.com/think/topics/react-agent\
    Iterates reasoning and actions with observations. Forge: bounded
    inspect/act/observe cycles.
-   **ReWOO** --- https://www.ibm.com/think/topics/rewoo\
    Plans tool dependencies before observations. Forge: selective use
    for predictable read-only tasks, never as a way to skip observing
    CAD write results.

## 5. Multi-agent systems

-   **Multi-agent systems** ---
    https://www.ibm.com/think/topics/multiagent-system\
    Multiple agents cooperate on tasks. Forge: future specialist agents,
    one owner for CAD writes.
-   **Multi-agent collaboration** ---
    https://www.ibm.com/think/topics/multi-agent-collaboration\
    Work decomposition, message passing, resource allocation and
    conflict resolution. Forge: typed specialist contracts later; no
    concurrent uncontrolled writes.

## 6. Protocols

-   **AI agent protocols** ---
    https://www.ibm.com/think/topics/ai-agent-protocols\
    Protocols standardize communication; they do not replace
    orchestration.
-   **ACP** ---
    https://www.ibm.com/think/topics/agent-communication-protocol\
    IBM page explicitly notes ACP merged with A2A under the Linux
    Foundation and active ACP development is winding down. Do not adopt
    ACP for a new Forge implementation.
-   **A2A** --- https://www.ibm.com/think/topics/agent2agent-protocol\
    Interoperability between independent agents. Forge: future
    integration for external CAE/manufacturing agents.
-   **MCP** --- https://www.ibm.com/think/topics/model-context-protocol\
    Standard tool/context integration. Forge: expose tools through MCP
    if useful; MCP is not the CAD kernel or workflow engine.

## 7. Lifecycle, testing and deployment

-   **ADLC** ---
    https://www.ibm.com/think/topics/agent-development-lifecycle-adlc\
    Iterative development, test, deployment and refinement.
-   **Lifecycle management** ---
    https://www.ibm.com/think/topics/agent-lifecycle-management\
    Manage prompts, models, tools, permissions, evidence and safeguards.
-   **Deployment** ---
    https://www.ibm.com/think/topics/ai-agent-deployment\
    Integrate into real workflows and monitor continuously.
-   **Testing** --- https://www.ibm.com/think/topics/ai-agent-testing\
    Test intermediate actions/tool sequences as well as final responses.
    Forge benchmark must include real Fusion models and regression
    checks.

## 8. Frameworks

-   **Framework comparison** ---
    https://www.ibm.com/think/insights/top-ai-agent-frameworks\
    Use as a landscape, not a universal ranking.
-   **AutoGen** --- https://www.ibm.com/think/topics/autogen\
    Multi-agent collaboration and message passing; not required for
    initial single-orchestrator design.
-   **BeeAI** --- https://www.ibm.com/think/topics/beeai\
    Framework-agnostic agent discovery/deployment platform; evaluate
    only if cross-framework discovery is needed.
-   **ChatDev** --- https://www.ibm.com/think/topics/chatdev\
    Role-based virtual software company; useful analogy for role
    decomposition, not a CAD execution foundation.
-   **watsonx Agents** ---
    https://www.ibm.com/think/topics/watsonx-agents\
    IBM-managed business agent offering; evaluate if IBM enterprise
    alignment is required.
-   **LangChain** --- https://www.ibm.com/think/topics/langchain\
    Model, prompt, tool and data-source integrations; can complement
    LangGraph.
-   **LangGraph** --- https://www.ibm.com/think/topics/langgraph\
    Stateful graph workflows; recommended initial orchestrator for
    persistence, conditional routing, approvals and recovery.

## 9. Governance and operations

-   **Governance** ---
    https://www.ibm.com/think/insights/ai-agent-governance\
    Autonomous tool use creates governance needs. Forge: permission,
    approval and traceability first-class.
-   **Evaluation** ---
    https://www.ibm.com/think/topics/ai-agent-evaluation\
    Evaluate task execution, tool use, accuracy and efficiency, not just
    fluent text.
-   **Management** ---
    https://www.ibm.com/think/topics/ai-agent-management\
    Combine technical controls and operational policies.
-   **Security** --- https://www.ibm.com/think/topics/ai-agent-security\
    Protect agents and connected tools/systems. Forge: secure local
    connector, authorization and project isolation.
-   **Agent sprawl** ---
    https://www.ibm.com/think/topics/ai-agent-sprawl\
    Uncoordinated agents create duplication, fragmented data and
    governance gaps. Forge: one orchestrator and agent/tool inventory.

## 10. RAG

-   **Agentic RAG** --- https://www.ibm.com/think/topics/agentic-rag\
    Dynamic multi-source retrieval. Forge: begin with hybrid search, add
    agentic routing for complex queries.
-   **Agentic chunking** ---
    https://www.ibm.com/think/topics/agentic-chunking\
    Context-aware segmentation. Forge: preserve requirements, tables,
    units, page/sheet provenance; use selectively.

## 11. Tutorials

-   **CrewAI multi-agent call analysis** ---
    https://www.ibm.com/think/tutorials/multi-agent-collaboration-call-analysis-watsonx-ai-crewai\
    Demonstrates role-based collaboration. Transfer decomposition
    pattern, not use case.
-   **Langfuse observability** ---
    https://www.ibm.com/think/tutorials/ai-agent-observability-langfuse-watsonx-orchestrate\
    Supports traceability of multi-step decisions and tool calls. Forge
    should trace request → retrieval → plan → approval → CAD command →
    verification.
-   **Human-in-the-loop** ---
    https://www.ibm.com/think/tutorials/human-in-the-loop-ai-agent-langraph-watsonx-ai\
    Supports pause/resume around human decisions. Forge approval binds
    to plan and command hashes.
-   **Agentic RAG tutorial** ---
    https://www.ibm.com/think/tutorials/agentic-rag\
    Useful retrieval workflow patterns; preserve source provenance and
    separate CAD data from document retrieval.
-   **Corrective RAG** ---
    https://www.ibm.com/think/tutorials/build-corrective-rag-agent-granite-tavily\
    Relevance scoring, query rewriting, source verification and
    constrained generation. Forge should flag weak/conflicting evidence
    instead of inventing answers.

## 12. Additional research

-   **NVIDIA RL for agents** ---
    https://developer.nvidia.com/blog/mastering-agentic-techniques-ai-agent-reinforcement-learning/\
    Discusses RLHF/RLVR and verifiable rewards. Forge should build
    verifiers and benchmarks before training.
-   **Microsoft Agent Lightning** ---
    https://www.microsoft.com/en-us/research/blog/agent-lightning-adding-reinforcement-learning-to-ai-agents-without-code-rewrites/\
    Separates agent execution from model training and captures
    state/action/reward transitions. Future research only after quality
    execution data exists.

## 13. Decisions derived from research

1.  LangGraph is the initial orchestrator.
2.  LangChain integrations may support models/tools/retrieval.
3.  MCP is an optional tool interface, not an execution engine.
4.  A2A is deferred.
5.  ACP is not selected due to the source's migration notice.
6.  ReAct is used for bounded inspection and action cycles.
7.  ReWOO is selective for predictable read-only tasks.
8.  Multi-agent systems are deferred until measured need.
9.  RAG preserves project scope and exact citations.
10. Governance, approval, testing and observability are core
    requirements.
11. RL/Agent Lightning follows benchmark and verifier maturity.
12. Deterministic CAD execution and verification matter more than agent
    count.

## 14. Source limitations

The sources are mostly conceptual and tutorial material, not automotive
CAD standards. Tutorials demonstrate specific vendor stacks and do not
mandate their adoption. Verify current official framework and protocol
documentation before implementation. No supplied source establishes that
an LLM can independently certify a CAD design as safe or
production-ready.


## 15. Added source — Loop Engineering (IBM)

- **Loop Engineering** — https://www.ibm.com/think/topics/loop-engineering
- **Core cycle:** Goal → Action → Observation → Adjustment.
- **Goal:** explicit, scoped goals with testable subtasks and verifiable stopping criteria.
- **Action:** execute a bounded step that advances the goal.
- **Observation:** inspect the actual result, such as CI test output or CAD model state.
- **Adjustment:** use observed feedback to change the next action.
- **Supporting components:** automation/scheduling, hooks, context engineering, tool access, worktrees, skills, subagents and a persistent “spine”.
- **Quality and governance:** maker/checker review and human oversight; guard against unverified code, comprehension debt and intent debt.

Forge implementation is defined in `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md`. It explicitly separates the software delivery loop from the CAD engineering loop.
