import { api, getErrorMessage } from "./client";
import {saveCanvas} from "./canvas";
import {createBlock} from "./blocks";
import {createGate} from "./gates";
import {createFailureMode} from "./failureModes";
import {restoreDirect,templateFlow} from "../utils/direct-flow";
import {flowToCanvas} from "../utils/flow-to-canvas";
import type {EquipmentTemplate} from "../data/equipment-templates";
import type { Block, Gate, System } from "../types/api";

export async function listSystems() {
  const response = await api.get<System[]>("/systems");
  return response.data;
}

export async function createSystem(name: string, template?: EquipmentTemplate) {
  const {data:system} = await api.post<System>("/systems", { name });
  const blocks: Block[] = [];
  const votes: Gate[] = [];
  try {
    if (template) {
      for (const gate of [template.rootGate, ...template.gates]) {
        if (gate.type==="koon") votes.push(await createGate(system.name,gate));
      }
      for (const {gate,position,modes,...payload} of template.blocks) {
        const block = await createBlock(system.name,payload);
        blocks.push(block);
        for (const mode of modes ?? []) await createFailureMode(system.name,block.name,mode);
      }
    }
    const flow = template ? templateFlow(template,blocks,votes)
      : restoreDirect([],[],{version:4,nodes:[],edges:[],viewport:null});
    const canvas = flowToCanvas(flow.nodes,flow.edges,{x:0,y:0,zoom:1});
    await saveCanvas(system.name,{...canvas,viewport:null});
  } catch (error) {
    throw new Error("Sistema "+system.name+" criado, mas o diagrama ficou incompleto. "+getErrorMessage(error));
  }
  return system;
}

export async function updateSystem(name: string, nextName: string) {
  const response = await api.patch<System>(`/systems/${encodeURIComponent(name)}`, { name: nextName });
  return response.data;
}

export async function deleteSystem(name: string) {
  await api.delete(`/systems/${encodeURIComponent(name)}`);
}
