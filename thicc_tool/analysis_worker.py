"""Isolated analysis: no Tk calls; result published by parent only on success."""
import sys,pickle,traceback
if __name__=='__main__':
    try:
        mode=sys.argv[3] if len(sys.argv)>3 else 'diagnose'
        if mode=='diagnose':
            import argparse
            from detection_pipeline import run_detection
            from wwmi_ini import find_ini
            from wwmi_body_analysis import diagnose_prepared
            from analysis_context import AnalysisOptions, default_detection_mode
            parser=argparse.ArgumentParser(description='Thicc Tool analysis worker')
            parser.add_argument('--force',action='store_true')
            parser.add_argument('--wardrobe',choices=('preserve','automatic'),default=None)
            parser.add_argument('--analysis-profile',choices=('production','research'),default='production')
            parser.add_argument('--detection-mode',choices=('fast','full'),default=default_detection_mode())
            parser.add_argument('--debug',action='store_true')
            args=parser.parse_args(sys.argv[4:])
            opts=AnalysisOptions(debug=args.debug,detection_mode=args.detection_mode,analysis_profile=args.analysis_profile)
            proposal=None if args.wardrobe is None else args.wardrobe=='automatic'
            result=diagnose_prepared(sys.argv[1],run_detection,find_ini,force=args.force,automatic_proposal=proposal,options=opts)
            print('[Patch 02J-I-D] Independent Detection Pipeline completed | source=%s | ready=%s' %
                  (result.get('_cache', {}).get('source', 'unknown'), bool(result.get('ready'))), flush=True)
        elif mode=='body-output':
            # Trusted, private IPC file made by the current GUI process. The
            # existing session generation registry travels with the request;
            # no second persistent generation cache is introduced.
            from morphology_library import _SESSION_RESULTS
            from wwmi_body_output import run
            with open(sys.argv[4],'rb') as f: request=pickle.load(f)
            _SESSION_RESULTS.update(request['session'])
            body_result=run(sys.argv[1],request['key'],request['mode'],request['parameters'],known_catalog=request.get('known_catalog'),fallback_key=request.get('fallback_key'))
            result={'body_result':body_result,'session':_SESSION_RESULTS}
        elif mode=='dry':
            import morphology_pipeline as te
            # Optional reusable baseline for the GUI's Belly-only live requests.
            # Failure to prepare it must never prevent an ordinary Preview.
            from pathlib import Path
            from live_preview import capture_baseline, store_baseline
            from wwmi_multibuffer import find_multibuffer_ini, preview
            authored_ini=find_multibuffer_ini(sys.argv[1])
            if authored_ini is not None:
                result=preview(sys.argv[1],authored_ini,te.run_morphology)
            else:
                baseline={}
                def observe(event,d):
                    if event=='before_belly':
                        try: baseline.update(capture_baseline(d))
                        except Exception: print('[Live] Baseline capture unavailable; manual preview continues.')
                result=te.run_morphology(sys.argv[1],mode,observer=observe)
                if baseline and isinstance(result,dict) and result.get('preview_positions') is not None:
                    try: store_baseline(Path(sys.argv[2]).parent/'belly_baseline.pkl',baseline,sys.argv[1],te.find_ini(sys.argv[1]))
                    except Exception: print('[Live] Baseline cache unavailable; manual preview continues.')
        else:
            import morphology_pipeline as te
            result=te.run_morphology(sys.argv[1],mode)
        with open(sys.argv[2],'wb') as f: pickle.dump(result,f)
    except BaseException:
        traceback.print_exc(); sys.exit(1)
