RESOURCES = {'customers':'مشتریان','activities':'فعالیت‌ها','complaints':'شکایات','notes':'یادداشت‌ها','marketers':'بازاریاب‌ها','reports':'گزارش‌ها','sales':'فروش','purchases':'خرید','notifications':'اعلان‌ها','settings':'تنظیمات'}
OPERATIONS = ['view','create','update','delete']
def resource_for(path):
    if '/notes/' in path: return 'notes'
    if path.startswith('/api/accounts/marketers/'): return 'marketers'
    if path.startswith('/api/settings/'): return 'settings'
    for name in RESOURCES:
        if path.startswith('/api/'+name+'/'): return name
    return None
def operation_for(request):
    if request.method in {'GET','HEAD','OPTIONS'}: return 'view'
    if request.method == 'DELETE': return 'delete'
    if request.method in {'PATCH','PUT'}: return 'update'
    if request.path.endswith(('/read/','/cancel/')): return 'update'
    return 'create'
def base_matrix(role):
    matrix = {r:{o:role=='MANAGER' for o in OPERATIONS} for r in RESOURCES}
    if role == 'MARKETER':
        for r in ['customers','activities','marketers','reports']: matrix[r]['view']=True
        for o in OPERATIONS: matrix['activities'][o]=True
        for o in ['create','update']: matrix['customers'][o]=True
    if role == 'SECRETARY':
        for r in ['customers','activities','reports']: matrix[r]['view']=True
        for o in ['create','update']: matrix['customers'][o]=True
    return matrix
