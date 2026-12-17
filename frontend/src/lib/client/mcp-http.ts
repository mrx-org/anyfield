import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { auth, type OAuthClientProvider, UnauthorizedError } from "@modelcontextprotocol/sdk/client/auth.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import type {
  OAuthClientInformationMixed,
  OAuthClientMetadata,
  OAuthTokens,
} from "@modelcontextprotocol/sdk/shared/auth.js";
import {
  type CallContext,
  callMeta,
  newCallContext,
  openInWorkspace,
  resultMeta,
  type ToolAnswer,
  type Transport,
  unwrapResult,
} from "./transport";

// v2: AuthKit. Older entries (GitHub OAuth app) are not reused.
const STORE_PREFIX = "anyfield.oauth.v2.";
const RETURN_PATH = `${STORE_PREFIX}returnPath`;

/** Thrown when a tool needed a login and the page is now on its way to the login (AuthKit). */
export class LoginRedirect extends Error {
  constructor() {
    super("Redirecting to login");
    this.name = "LoginRedirect";
  }
}

/**
 * Web app: MCP over HTTP to `/mcp`, which needs a login for every request.
 * Without a token the first request gets a 401; the SDK then runs the OAuth
 * flow (dynamic client registration at AuthKit, PKCE) and the page goes to the
 * login and back (`ensureLogin`). Access tokens live 5 min: `offline_access`
 * gets a refresh token, so the SDK renews them instead of sending the user to
 * log in again. The local test server runs without OAuth: there every call
 * passes without a token.
 */
export class McpHttpTransport implements Transport {
  private client: Client | null = null;
  private http: StreamableHTTPClientTransport | null = null;
  readonly auth: BrowserOAuthProvider;
  readonly context: CallContext = newCallContext();

  constructor(private serverUrl: URL = new URL("/mcp", location.origin)) {
    this.auth = new BrowserOAuthProvider(new URL("/", location.origin).href);
  }

  private async connect(): Promise<Client> {
    if (this.client) return this.client;
    this.http = new StreamableHTTPClientTransport(this.serverUrl, { authProvider: this.auth });
    const client = new Client({ name: "anyfield-web", version: "0.1.0" });
    await client.connect(this.http);
    this.client = client;
    return client;
  }

  async callTool(name: string, args: Record<string, unknown> = {}): Promise<unknown> {
    return (await this.callToolMeta(name, args)).value;
  }

  async callToolMeta(name: string, args: Record<string, unknown>, meta: Record<string, unknown> = {}): Promise<ToolAnswer> {
    try {
      const client = await this.connect();
      // Who calls, for the history and the log (the server forgets `initialize` between requests)
      const result = (await client.callTool({
        name,
        arguments: args,
        _meta: { ...callMeta("anyfield-web", this.context), ...meta },
      })) as Parameters<typeof unwrapResult>[1];
      return { value: unwrapResult(name, result), meta: resultMeta(result) };
    } catch (e) {
      if (e instanceof UnauthorizedError) throw new LoginRedirect();
      throw e;
    }
  }

  /** Connect, logging in first if needed: then the browser leaves for the login
   * (`LoginRedirect`) and comes back to this page. */
  async ensureLogin(): Promise<void> {
    try {
      await this.connect();
    } catch (e) {
      if (e instanceof UnauthorizedError) throw new LoginRedirect();
      throw e;
    }
  }

  /** The website shows its tools in the workspace. */
  async openTool(tool: string, options: Record<string, unknown> = {}): Promise<void> {
    if (!openInWorkspace(tool, options)) throw new Error(`No workspace on this page to show ${tool} in.`);
  }

  /** A fresh access token: renewed with the refresh token, so whoever gets it (the
   * AI chat's agent) has the full 5 minutes. Without a login: null; a login that can
   * no longer be renewed sends the page to log in again. */
  async bearer(): Promise<string | null> {
    if (!this.auth.tokens()) return null;
    if ((await auth(this.auth, { serverUrl: this.serverUrl })) === "REDIRECT") throw new LoginRedirect();
    return this.auth.tokens()?.access_token ?? null;
  }

  get loggedIn(): boolean {
    return this.auth.tokens() !== undefined;
  }

  /** Call once at startup: completes a login if the page is the OAuth redirect target. */
  async completeLogin(): Promise<void> {
    const params = new URLSearchParams(location.search);
    const code = params.get("code");
    if (!code || !this.auth.codeVerifierOrNull()) return;
    this.http ??= new StreamableHTTPClientTransport(this.serverUrl, { authProvider: this.auth });
    await this.http.finishAuth(code);
    this.auth.invalidateCredentials("verifier");
    this.client = null; // reconnect with the token
    const back = sessionStorage.getItem(RETURN_PATH) ?? "/";
    sessionStorage.removeItem(RETURN_PATH);
    history.replaceState(null, "", back);
  }

  logout(): void {
    this.auth.invalidateCredentials("tokens");
    this.client = null;
  }
}

class BrowserOAuthProvider implements OAuthClientProvider {
  constructor(readonly redirectUrl: string) {}

  get clientMetadata(): OAuthClientMetadata {
    return {
      client_name: "anyfield web",
      redirect_uris: [this.redirectUrl],
      grant_types: ["authorization_code", "refresh_token"],
      response_types: ["code"],
      token_endpoint_auth_method: "none",
      scope: "openid offline_access",
    };
  }

  private get<T>(key: string): T | undefined {
    const raw = localStorage.getItem(STORE_PREFIX + key);
    return raw ? (JSON.parse(raw) as T) : undefined;
  }

  private set(key: string, value: unknown): void {
    localStorage.setItem(STORE_PREFIX + key, JSON.stringify(value));
  }

  clientInformation = () => this.get<OAuthClientInformationMixed>("client");
  saveClientInformation = (info: OAuthClientInformationMixed) => this.set("client", info);
  tokens = () => this.get<OAuthTokens>("tokens");
  saveTokens = (tokens: OAuthTokens) => this.set("tokens", tokens);
  saveCodeVerifier = (v: string) => this.set("verifier", v);
  codeVerifierOrNull = () => this.get<string>("verifier") ?? null;

  codeVerifier(): string {
    const v = this.codeVerifierOrNull();
    if (!v) throw new Error("No PKCE code verifier saved");
    return v;
  }

  redirectToAuthorization(url: URL): void {
    sessionStorage.setItem(RETURN_PATH, location.pathname + location.hash);
    location.assign(url);
  }

  invalidateCredentials(scope: "all" | "client" | "tokens" | "verifier" | "discovery"): void {
    const keys = { all: ["client", "tokens", "verifier"], client: ["client"], tokens: ["tokens"], verifier: ["verifier"], discovery: [] }[scope];
    for (const k of keys) localStorage.removeItem(STORE_PREFIX + k);
  }
}
