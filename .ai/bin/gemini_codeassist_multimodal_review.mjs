#!/usr/bin/env node

import { readFile } from 'node:fs/promises';
import { extname } from 'node:path';
import { OAuth2Client } from '/usr/lib/node_modules/@google/gemini-cli/node_modules/google-auth-library/build/src/index.js';
import { FileTokenStorage } from '/usr/lib/node_modules/@google/gemini-cli/node_modules/@google/gemini-cli-core/dist/src/mcp/token-storage/file-token-storage.js';
import { setupUser } from '/usr/lib/node_modules/@google/gemini-cli/node_modules/@google/gemini-cli-core/dist/src/code_assist/setup.js';
import { CodeAssistServer } from '/usr/lib/node_modules/@google/gemini-cli/node_modules/@google/gemini-cli-core/dist/src/code_assist/server.js';

const TOKEN_SERVICE_NAME = 'gemini-cli-oauth';
const TOKEN_ACCOUNT_NAME = 'main-account';
const DEFAULT_MODEL = process.env.GEMINI_REVIEW_MODEL || 'gemini-2.5-pro';
const PLAINTEXT_CREDENTIALS_FILE =
  process.env.GEMINI_OAUTH_CREDENTIALS_FILE ||
  `${process.env.HOME || '/home/daniel'}/.config/glassesai/gemini_oauth.json`;
const OAUTH_CLIENT_CONFIG_FILE =
  process.env.GEMINI_OAUTH_CLIENT_CONFIG_FILE ||
  `${process.env.HOME || '/home/daniel'}/.config/glassesai/gemini_oauth_client.json`;

function usage() {
  console.error('Usage: gemini_codeassist_multimodal_review.mjs REQUEST_FILE IMAGE_FILE OUTPUT_FILE [MODEL]');
  process.exit(2);
}

function mimeTypeFor(imagePath) {
  const extension = extname(imagePath).toLowerCase();
  switch (extension) {
    case '.jpg':
    case '.jpeg':
      return 'image/jpeg';
    case '.png':
      return 'image/png';
    case '.webp':
      return 'image/webp';
    default:
      throw new Error(`Unsupported image type for ${imagePath}`);
  }
}

async function loadStoredToken() {
  try {
    const plaintext = JSON.parse(await readFile(PLAINTEXT_CREDENTIALS_FILE, 'utf8'));
    if (plaintext?.refresh_token) {
      return {
        accessToken: plaintext.access_token,
        refreshToken: plaintext.refresh_token,
        tokenType: plaintext.token_type,
        scope: plaintext.scope,
        expiresAt: plaintext.expiry_date,
      };
    }
  } catch {
    // Fall through to Gemini CLI storage.
  }

  const storage = new FileTokenStorage(TOKEN_SERVICE_NAME);
  const credentials = await storage.getCredentials(TOKEN_ACCOUNT_NAME);
  if (!credentials?.token) {
    throw new Error('No stored Gemini OAuth token found for main-account.');
  }
  return credentials.token;
}

async function loadOauthClientConfig() {
  if (process.env.GEMINI_OAUTH_CLIENT_ID && process.env.GEMINI_OAUTH_CLIENT_SECRET) {
    return {
      clientId: process.env.GEMINI_OAUTH_CLIENT_ID,
      clientSecret: process.env.GEMINI_OAUTH_CLIENT_SECRET,
    };
  }

  try {
    const config = JSON.parse(await readFile(OAUTH_CLIENT_CONFIG_FILE, 'utf8'));
    if (config?.client_id && config?.client_secret) {
      return {
        clientId: config.client_id,
        clientSecret: config.client_secret,
      };
    }
  } catch {
    // Fall through to explicit error below.
  }

  throw new Error(
    `Missing Gemini OAuth client config. Set GEMINI_OAUTH_CLIENT_ID and GEMINI_OAUTH_CLIENT_SECRET or create ${OAUTH_CLIENT_CONFIG_FILE}.`,
  );
}

async function buildClient() {
  const token = await loadStoredToken();
  const oauthConfig = await loadOauthClientConfig();
  const client = new OAuth2Client({
    clientId: oauthConfig.clientId,
    clientSecret: oauthConfig.clientSecret,
  });

  client.setCredentials({
    access_token: token.accessToken,
    refresh_token: token.refreshToken,
    token_type: token.tokenType,
    scope: token.scope,
    expiry_date: token.expiresAt,
  });

  await client.getAccessToken();
  return client;
}

async function main() {
  const [, , requestFile, imageFile, outputFile, modelArg] = process.argv;
  if (!requestFile || !imageFile || !outputFile) {
    usage();
  }

  const [prompt, imageBytes] = await Promise.all([
    readFile(requestFile, 'utf8'),
    readFile(imageFile),
  ]);
  const model = modelArg || DEFAULT_MODEL;
  const client = await buildClient();
  const user = await setupUser(client, undefined, {});
  const server = new CodeAssistServer(
    client,
    user.projectId,
    {},
    'glassesai-review',
    user.userTier,
    user.userTierName,
    user.paidTier,
    undefined,
  );

  const response = await server.generateContent(
    {
      model,
      contents: [
        {
          role: 'user',
          parts: [
            { text: prompt },
            {
              inlineData: {
                mimeType: mimeTypeFor(imageFile),
                data: imageBytes.toString('base64'),
              },
            },
          ],
        },
      ],
      config: { temperature: 0 },
    },
    `review-${Date.now()}`,
    undefined,
  );

  const text = response.text || 'No review content returned.';
  process.stdout.write(text);
}

main().catch((error) => {
  const message = error instanceof Error ? error.message : String(error);
  console.error(message);
  process.exit(1);
});
