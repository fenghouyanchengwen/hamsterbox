from .server import mcp

if __name__ == "__main__":
    # stdio：stdin/stdout 只承载 MCP 协议；日志走 stderr。
    mcp.run(transport="stdio")
