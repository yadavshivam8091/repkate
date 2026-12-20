// GENERATED FILE — do not edit.
// Written by scripts/generate-connector-registry.mjs, which runs on prebuild and
// pretest. Add a connector by creating src/custom/<provider>/index.ts; it appears
// here automatically.
import type { RepkateConnector } from './types.js';
import bharatpe from './bharatpe/index.js';
import delhivery from './delhivery/index.js';
import flipkart from './flipkart/index.js';
import fssai from './fssai/index.js';
import gstn from './gstn/index.js';
import jsonata from './jsonata/index.js';
import mca21 from './mca21/index.js';
import meesho from './meesho/index.js';
import paytm from './paytm/index.js';
import phonepe from './phonepe/index.js';
import profitbooks from './profitbooks/index.js';
import shiprocket from './shiprocket/index.js';
import tally from './tally/index.js';
import traces from './traces/index.js';
import udyam from './udyam/index.js';

export const CONNECTORS: Record<string, RepkateConnector> = Object.fromEntries(
  [bharatpe, delhivery, flipkart, fssai, gstn, jsonata, mca21, meesho, paytm, phonepe, profitbooks, shiprocket, tally, traces, udyam].map((connector) => [connector.provider, connector]),
);
