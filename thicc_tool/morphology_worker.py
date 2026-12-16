"""Morphology-only subprocess entry; accepted anatomy is consumed, not produced."""
import sys,pickle,traceback


def run(model, output, mode, extra):
    if mode == 'live':
        from live_preview import run as live
        live(model,output,*extra)
        print('[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Morphology | operation=live',flush=True)
        return
    if mode=='body-output':
        # Trusted, private IPC file made by the current GUI process. The
        # existing session generation registry travels with the request;
        # no second persistent generation cache is introduced.
        from morphology_library import _SESSION_RESULTS
        from wwmi_body_output import run
        with open(extra[0],'rb') as f: request=pickle.load(f)
        _SESSION_RESULTS.update(request['session'])
        body_result=run(model,request['key'],request['mode'],request['parameters'],known_catalog=request.get('known_catalog'),fallback_key=request.get('fallback_key'))
        result={'body_result':body_result,'session':_SESSION_RESULTS}
    elif mode=='dry':
        import morphology_pipeline as te
        # Optional reusable baseline for the GUI's Belly-only live requests.
        # Failure to prepare it must never prevent an ordinary Preview.
        from pathlib import Path
        from live_preview import capture_baseline, store_baseline, signature
        from wwmi_multibuffer import find_multibuffer_ini, preview
        authored_ini=find_multibuffer_ini(model)
        if authored_ini is not None:
            result=preview(model,authored_ini,te.run_morphology)
        else:
            baseline={}
            from accepted_context import read_settings
            try:
                cfg=read_settings(model)
                expected=signature(model,te.find_ini(model),cfg.get('morphology_engine','Legacy'),cfg)
            except (OSError,ValueError,KeyError,TypeError):
                expected=None
            def observe(event,d):
                if event=='before_belly':
                    try: baseline.update(capture_baseline(d))
                    except Exception: print('[Live] Baseline capture unavailable; manual preview continues.')
            result=te.run_morphology(model,mode,observer=observe)
            if expected is not None and baseline and isinstance(result,dict) and result.get('preview_positions') is not None:
                try: store_baseline(Path(output).parent/'belly_baseline.pkl',baseline,model,te.find_ini(model),cfg,expected=expected)
                except Exception: print('[Live] Baseline cache unavailable; manual preview continues.')
    elif mode in ('write','restore'):
        import morphology_pipeline as te
        result=te.run_morphology(model,mode)
    else:
        raise ValueError('Unsupported morphology worker operation: '+mode)
    with open(output,'wb') as f: pickle.dump(result,f)
    print('[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Morphology | operation='+mode,flush=True)


if __name__=='__main__':
    try: run(sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4:])
    except BaseException:
        traceback.print_exc(); sys.exit(1)
