import { serve } from "bun";

// MIME type mapping for common file types
const mimeTypes = {
	".html": "text/html",
	".js": "application/javascript",
	".mjs": "application/javascript",
	".css": "text/css",
	".json": "application/json",
	".png": "image/png",
	".jpg": "image/jpeg",
	".jpeg": "image/jpeg",
	".gif": "image/gif",
	".svg": "image/svg+xml",
	".ico": "image/x-icon",
	".woff": "font/woff",
	".woff2": "font/woff2",
	".ttf": "font/ttf",
	".webp": "image/webp",
};

const getMimeType = (filePath) => {
	const ext = filePath.substring(filePath.lastIndexOf("."));
	return mimeTypes[ext] || "application/octet-stream";
};

// Content Security Policy for the deployed app. Browsers enforce it together
// with the looser <meta> policy in index.html (which local development
// needs), so the stricter rules here win. Inline scripts are allowed only by
// the hash of the ones in the built index.html, so an injected script cannot
// run, and nothing may use eval.
const inlineScriptHashes = async () => {
	const html = await Bun.file("./dist/index.html").text();
	const hashes = [];
	for (const [, body] of html.matchAll(
		/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g
	)) {
		const digest = new Bun.CryptoHasher("sha256").update(body).digest("base64");
		hashes.push(`'sha256-${digest}'`);
	}
	return hashes;
};

const CONTENT_SECURITY_POLICY = [
	"default-src 'self'",
	`script-src 'self' ${(await inlineScriptHashes()).join(" ")}`,
	"worker-src 'self' blob:",
	"style-src 'self' 'unsafe-inline'",
	"img-src 'self' data: blob: https:",
	"font-src 'self' data:",
	"connect-src 'self' https://*.ingest.us.sentry.io",
	"frame-src 'self' blob:",
	"object-src 'none'",
	"base-uri 'self'",
	"form-action 'self'",
	"frame-ancestors 'none'",
].join("; ");

const server = serve({
	port: 3000,
	hostname: "0.0.0.0",
	async fetch(req) {
		const url = new URL(req.url);
		let filePath = url.pathname;

		// Default to index.html for SPA routing
		if (filePath === "/" || !filePath.includes(".")) {
			filePath = "/index.html";
		}

		try {
			const file = Bun.file(`./dist${filePath}`);
			if (await file.exists()) {
				const mimeType = getMimeType(filePath);
				const headers = {
					"Content-Type": mimeType,
					"X-Content-Type-Options": "nosniff",
					"X-Frame-Options": "DENY",
					"X-XSS-Protection": "1; mode=block",
					"Referrer-Policy": "strict-origin-when-cross-origin",
					"Permissions-Policy":
						"camera=(), microphone=(), geolocation=(), payment=()",
				};

				if (mimeType === "text/html") {
					headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY;
				}

				// Add caching headers for static assets
				if (
					filePath.match(
						/\.(js|mjs|css|png|jpg|jpeg|gif|svg|ico|woff|woff2|ttf|webp)$/
					)
				) {
					headers["Cache-Control"] = "public, max-age=31536000, immutable";
				} else {
					// HTML and other non-asset files should not be cached
					headers["Cache-Control"] = "no-store, no-cache, must-revalidate";
					headers["Pragma"] = "no-cache";
				}

				return new Response(file, { headers });
			}

			// Missing static assets get a 404 rather than index.html, so a stale
			// chunk hash after a deployment fails cleanly instead of returning
			// HTML with a JavaScript MIME expectation.
			if (
				filePath.startsWith("/assets/") ||
				/\.(js|mjs|css|map|png|jpg|jpeg|gif|svg|ico|woff2?|ttf|webp)$/i.test(
					filePath
				)
			) {
				return new Response("Not found", {
					status: 404,
					headers: {
						"Content-Type": "text/plain",
						"Cache-Control": "no-store",
						"X-Content-Type-Options": "nosniff",
					},
				});
			}

			// Fallback to index.html for client-side routing
			const indexFile = Bun.file("./dist/index.html");
			return new Response(indexFile, {
				headers: {
					"Content-Type": "text/html",
					"Cache-Control": "no-store, no-cache, must-revalidate",
					"Content-Security-Policy": CONTENT_SECURITY_POLICY,
					Pragma: "no-cache",
					"X-Content-Type-Options": "nosniff",
					"X-Frame-Options": "DENY",
					"X-XSS-Protection": "1; mode=block",
					"Referrer-Policy": "strict-origin-when-cross-origin",
					"Permissions-Policy":
						"camera=(), microphone=(), geolocation=(), payment=()",
				},
			});
		} catch (error) {
			console.error("Server error:", error);
			return new Response("Internal Server Error", { status: 500 });
		}
	},
});

console.log(`🚀 Server running on http://localhost:${server.port}`);
