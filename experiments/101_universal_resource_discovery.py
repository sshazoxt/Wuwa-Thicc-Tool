"""Read-only discovery and independent detector input preparation."""
EXPERIMENT_INFO = {
    'description': '101 - Universal Resource Discovery',
    'objective': 'Discover all authored geometry, separate independent object/skeleton scopes, prepare detector-compatible inputs without running detectors.',
    'visual': 'Console, JSON inventory, canonical INI and binary detector inputs',
    'batch': True, 'writes': False, 'parameter_source': 'protocol',
    'parameters': 'Original buffers when backups exist; no morphology or automatic roles.',
    'source_only': True,
}
import argparse, os, re, json, time
from pathlib import Path
from collections import defaultdict
import numpy as np
from wwmi_draw_resources import analyze, SEC, COMP, section_values
from wwmi_geometry import load, named_draws, _palette_specs
from wwmi_canonical import canonical_ini


def files(root):
    return sorted(p for p in root.rglob('*') if p.is_file() and p.suffix.lower()=='.ini'
                  and not any('disabled' in x.lower() for x in p.relative_to(root).parts)
                  and p.resolve().is_relative_to(root) and not p.is_symlink())


def sections(path, seen=None, stack=None):
    # Repeatable control sections may occur more than once. Never merge
    # competing resource declarations or override hooks by guesswork.
    seen=set() if seen is None else seen
    stack=set() if stack is None else stack
    path=path.resolve()
    if path in stack: raise ValueError('Include cycle: '+str(path))
    if path in seen: return {}
    seen.add(path); stack.add(path); out={}; cur=None
    for n,raw in enumerate(path.read_text(encoding='utf-8-sig',errors='replace').splitlines(),1):
        line=raw.strip()
        if not line or not line.startswith(';') and not line.split(';',1)[0].strip(): continue
        if not line.startswith(';'): line=line.split(';',1)[0].strip()
        m=SEC.fullmatch(line)
        if m:
            cur=m[1].casefold()
            if cur in out and cur not in ('constants','present','include'): raise ValueError('Duplicate section: '+cur)
            out.setdefault(cur,[])
        elif cur is not None: out[cur].append((n,line,str(path)))
    for _,line,_ in out.pop('include',[]):
        if line.startswith(';') or '=' not in line: continue
        k,v=map(str.strip,line.split('=',1)); target=(path.parent/v.strip('"').replace('\\','/')).resolve()
        children=[target] if k.lower()=='include' else files(target) if k.lower()=='include_recursive' else []
        for child in children:
            for name,rows in sections(child,seen,stack).items():
                if name in out and name not in ('constants','present'): raise ValueError('Duplicate included section: '+name)
                out.setdefault(name,[]).extend(rows)
    stack.remove(path)
    return out


def run(root, output):
    root=root.resolve(); output=output.resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False)
    def rel(p): return os.path.relpath(p,root).replace('\\','/') if p else None
    ini_files=files(root); inventory=[]; bodies=[]; physical=defaultdict(list); issues=[]
    parsed={}; included=set(); env={}
    for ini in ini_files:
        text=ini.read_text(encoding='utf-8-sig',errors='replace')
        ns=re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)',text,re.I|re.M)
        namespace=ns[1].strip() if ns else ''
        for m in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)',text,re.I|re.M):
            if namespace: env['$\\'+namespace.lower()+'\\'+m[1].lower()]=float(m[2])
        item={'ini':rel(ini),'namespace':namespace,'classification':'auxiliary','errors':[], 'textual_indexed_draws':len(re.findall(r'^\s*(?:;[ \t]*)?drawindexed\s*=',text,re.I|re.M)), 'overlay_2d_hint':bool(re.search(r'(?im)^\s*topology\s*=\s*triangle_strip',text) and re.search(r'(?im)^\s*draw\s*=',text))}; inventory.append(item)
        if not re.search(r'^\s*(?:;\s*)?drawindexed\s*=',text,re.I|re.M) and not re.search(r'^\s*\[include\]',text,re.I|re.M): continue
        try:
            seen=set(); sec=sections(ini,seen); parsed[ini]=(sec,item); included.update(seen-{ini})
        except Exception as e: item['classification']='unresolved'; item['errors'].append(str(e)); issues.append(rel(ini)+': '+str(e))
    for ini,(sec,item) in parsed.items():
        if ini in included: item['classification']='included_dependency'; continue
        # A different override hash can represent a different runtime object.
        # Keep those scopes separate; no automatic anatomical merger.
        groups=defaultdict(list)
        for name,rows in sec.items():
            if COMP.fullmatch(name): groups[section_values(rows).get('hash','unknown').lower()].append(name)
        if not groups: item['classification']='unresolved_draw_source'; issues.append(rel(ini)+': no supported component entry hooks'); continue
        item['classification']='geometry_candidate'
        for hook_hash,hooks in sorted(groups.items()):
            b={'id':f'body_{len(bodies)+1:03d}','ini':rel(ini),'namespace':item['namespace'],'object_hash':hook_hash,'hooks':hooks,'classification':'independent_candidate','errors':[],'draws':[]}; bodies.append(b)
            try:
                subset={k:v for k,v in sec.items() if not COMP.fullmatch(k) or k in hooks}
                report=analyze(ini,validate=True,parsed_sections=subset)
                report['palette_specs']=_palette_specs(report,subset)
                report['default_environment']={**env,**{'$'+k:float(v) for k,v in report['variables'].items()},'$mod_enabled':1,'$object_detected':1,'$active':1}
                for key in report['default_environment']:
                    if re.fullmatch(r'\$merge_status_id(?:_\d+)?',key): report['default_environment'][key]=2
                b['warnings']=report['warnings']; b['resources']={k:rel(p) for k,p in report['resource_paths'].items()}
                for name,d in named_draws(report):
                    b['draws'].append({**d,'name':name,'source_file':rel(d['source_file']),'position':rel(d['position']),'index':rel(d['index'])})
                if not b['draws']: raise ValueError('No resolved indexed draws')
                g=load(ini,original=True,report=report)
                b['vertices']=len(g.positions); b['triangles']=len(g.indices)//3
                b['layout']=[{'position':rel(p),'vector':rel(v),'offset':s,'count':n,'position_original':Path(str(p)+'.orig').is_file(),'vector_original':Path(str(v)+'.orig').is_file()} for (p,v),(s,n) in g.origins.items()]
                for (p,v),(s,n) in g.origins.items():
                    for x in (p,v): physical[rel(x)].append(b['id'])
                used=np.unique(g.indices); verified=bool(g.bone_verified[used].all() and g.bone_ids.max()<=65535)
                b['global_bones_verified']=verified; b['local_bones_verified']=bool(g.local_verified[used].all()); b['local_conflict']=bool(g.local_conflict)
                b['bounds']=[g.positions[used].min(axis=0).tolist(),g.positions[used].max(axis=0).tolist()]
                # Export the exact production canonical contract only where the
                # existing adapter would accept it. Keep local evidence separate.
                dest=output/b['id']; dest.mkdir(exist_ok=True)
                np.savez_compressed(dest/'geometry_evidence.npz',positions=g.positions,indices=g.indices,vectors=g.vectors,texcoords=g.texcoords,local_ids=g.local_ids,bone_ids=g.bone_ids,bone_weights=g.bone_weights,bone_verified=g.bone_verified,local_verified=g.local_verified)
                b['draw_ranges']={k:list(v) for k,v in g.draws.items()}
                if verified or (b['local_bones_verified'] and not b['local_conflict'] and len(g.origins)==1):
                    authored,states=canonical_ini(g,root); mesh=dest/'Meshes'; mesh.mkdir(exist_ok=True)
                    arrays={'Position.buf':g.positions.astype('<f4'),'Vector.buf':g.vectors,'Index.buf':g.indices.astype('<u4'),'Blend.buf':np.concatenate((g.local_ids,np.rint(g.bone_weights*255).astype('u1')),axis=1),'BlendRemapVertexVG.buf':g.bone_ids.astype('<u2'),'TexCoord.buf':g.texcoords.astype('<f4')}
                    if not verified:
                        arrays.pop('BlendRemapVertexVG.buf')
                        authored=re.sub(rb'(?ms)^\[ResourceBlendRemapVertexVGBuffer\]\n.*?(?=^\[|\Z)',b'',authored)
                    for name,data in arrays.items(): data.tofile(mesh/name)
                    (dest/'mod.ini').write_bytes(authored)
                    from thicc_edit import parse_draws, load_bones
                    if parse_draws(str(dest/'mod.ini'))!=g.draws: raise ValueError('Canonical DrawIndexed round-trip mismatch')
                    ids,weights=load_bones(str(mesh),len(g.positions))
                    if not np.array_equal(ids,g.bone_ids if verified else g.local_ids) or not np.allclose(weights,g.bone_weights): raise ValueError('Bone loader round-trip mismatch')
                    b['detector_input']='verified_canonical' if verified else 'local_only_canonical'; b['default_states']=states
                else: b['detector_input']='not_ready_unverified_bone_namespace'
            except Exception as e:
                b['errors'].append(str(e)); issues.append(b['id']+': '+str(e)); b['detector_input']='not_ready'
            print(f"[101] {b['id']} | {b['ini']} | {hook_hash} | draws={len(b['draws'])} | vertices={b.get('vertices','?')} | {b.get('detector_input')} | {b['errors']}",flush=True)
    result={'source':str(root),'inis':inventory,'bodies':bodies,'shared_physical_buffers':{k:sorted(set(v)) for k,v in physical.items() if len(set(v))>1},'issues':issues,'grouping_policy':'Conservative candidates by INI and component override hash; alternative/complementary relationship unconfirmed; no numeric bone merging.'}
    (output/'101_inventory.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'[101] INIs={len(inventory)} | candidates={len(bodies)} | global={sum(b.get("detector_input")=="verified_canonical" for b in bodies)} | local={sum(b.get("detector_input")=="local_only_canonical" for b in bodies)} | issues={len(issues)}',flush=True)
    print('[Experiment 101 - Universal Resource Discovery] completed.',flush=True)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('mod',nargs='?'); p.add_argument('--output'); a=p.parse_args()
    source=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    out=Path(target)/'101_discovery' if target else Path.cwd().parent/'experiment_results'/('101_'+time.strftime('%Y%m%d_%H%M%S'))
    run(Path(source),out)
