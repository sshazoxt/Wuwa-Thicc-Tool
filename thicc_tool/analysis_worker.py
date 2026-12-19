"""Detection-only subprocess entry. No morphology or viewer dispatch."""
import sys,pickle,traceback


def diagnose(model, argv):
    import argparse
    from detection_pipeline import run_detection
    from wwmi_ini import find_ini
    from wwmi_body_analysis import diagnose_prepared
    from analysis_context import AnalysisOptions, default_detection_mode
    parser=argparse.ArgumentParser(description='Thicc Tool analysis worker')
    parser.add_argument('--force',action='store_true')
    parser.add_argument('--manual-roles',action='store_true')
    parser.add_argument('--wardrobe',choices=('preserve','automatic'),default=None)
    parser.add_argument('--analysis-profile',choices=('production','research'),default='production')
    parser.add_argument('--detection-mode',choices=('fast','full'),default=default_detection_mode())
    parser.add_argument('--debug',action='store_true')
    args=parser.parse_args(argv)
    opts=AnalysisOptions(debug=args.debug,detection_mode=args.detection_mode,analysis_profile=args.analysis_profile)
    proposal=None if args.wardrobe is None else args.wardrobe=='automatic'
    if args.manual_roles:
        if not args.force or proposal is not False:
            parser.error('Explicit Wardrobe requires --force --wardrobe preserve')
        from functools import partial
        run_detection=partial(run_detection,manual_roles=True)
    result=diagnose_prepared(model,run_detection,find_ini,force=args.force,automatic_proposal=proposal,options=opts)
    print('[Patch 02J-I-D] Independent Detection Pipeline completed | source=%s | ready=%s' %
          (result.get('_cache', {}).get('source', 'unknown'), bool(result.get('ready'))), flush=True)
    return result


def main(argv):
    model, output = argv[:2]
    if len(argv)>2 and argv[2]!='diagnose':
        raise ValueError('Detection worker accepts diagnose only.')
    result=diagnose(model,argv[3:])
    with open(output,'wb') as f: pickle.dump(result,f)
    print('[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Detection',flush=True)


if __name__=='__main__':
    try: main(sys.argv[1:])
    except BaseException:
        traceback.print_exc(); sys.exit(1)
