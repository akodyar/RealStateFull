export const labels={
 owner:'خاوەن موڵک',renter:'کرێچی',agent:'بریکار',admin:'بەڕێوەبەر',broker:'ناوبژیوان',manager:'بەڕێوەبەری موڵک',
 House:'خانوو',Apartment:'شوقە',Villa:'ڤێلا',Office:'نووسینگە',Shop:'دوکان',Commercial:'بازرگانی',Warehouse:'کۆگا',
 Draft:'ڕەشنووس',Available:'بەردەست',Reserved:'گیراوەتەوە',Rented:'بەکرێدراو',Unavailable:'بەردەست نییە',Archived:'ئەرشیفکراو','Under Maintenance':'لە چاککردنەوەدایە',
 'Awaiting Approval':'چاوەڕوانی پەسەندکردن','Awaiting Signature':'چاوەڕوانی واژۆ','Awaiting Legal Formalities':'چاوەڕوانی ڕێکاری یاسایی','Awaiting Required Payments':'چاوەڕوانی پارەدانە پێویستەکان',Active:'چالاک',Terminated:'کۆتایی هاتوو',Expired:'بەسەرچوو',Renewed:'نوێکراوەتەوە',
 Submitted:'نێردراوە',Approved:'پەسەندکراوە',Rejected:'ڕەتکراوەتەوە',Pending:'چاوەڕوان',Verified:'پشتڕاستکراوە',Accepted:'قبوڵ کراوە',Disabled:'ناچالاک',Yes:'بەڵێ',No:'نەخێر',Read:'خوێندراوەتەوە',New:'نوێ',Paid:'دراوە',Partial:'بەشێک دراوە',Due:'پێویستی بە پارەدانە',Overdue:'دواکەوتوو',
 Rent:'کرێ',Deposit:'بارمتە',Electricity:'کارەبا',Water:'ئاو',Security:'ئاسایش',Maintenance:'چاککردنەوە',Other:'هی تر',Brokerage:'کرێی ناوبژیوانی','Management fee':'کرێی بەڕێوەبردن','Platform fee':'کرێی سیستەم',
 Cash:'نەقد','Bank transfer':'گواستنەوەی بانکی',IQD:'د.ع',USD:'دۆلار',initial:'سەرەتایی',application:'داواکاری کرێ',viewing:'سەردان',
 collected:'ڕێژە لە کرێی وەرگیراو',contractual:'ڕێژە لە کرێی گرێبەست',fixed:'بڕی جێگیر',percent:'ڕێژەی سەدی',consumption:'بەپێی بەکارهێنان',variable:'گۆڕاو','one-time':'یەک جار',shared:'هاوبەش',
 Electrical:'کارەبایی',Plumbing:'بۆری و تەندروستی',HVAC:'ساردکەرەوە و گەرمکەرەوە',Structural:'بیناسازی',General:'گشتی',Low:'نزم',Normal:'ئاسایی',Urgent:'بەپەلە','Under Review':'لە پێداچوونەوەدایە',Scheduled:'کات بۆ دانراوە','In Progress':'لە جێبەجێکردندایە',Completed:'تەواوبووە',
 ku:'کوردی سۆرانی',en:'ئینگلیزی',ar:'عەرەبی',platform_contract:'کرێی گرێبەست',platform_rent:'کرێی پارەدانی کرێ',platform_service:'کرێی خزمەتگوزاری',
 ownership:'خاوەندارێتی',identity:'ناسنامە','signed contract':'گرێبەستی واژۆکراو','legal evidence':'بەڵگەی یاسایی',maintenance:'چاککردنەوە',inspection:'پشکنین','payment evidence':'بەڵگەی پارەدان',other:'هی تر',move_in:'کاتی نیشتەجێبوون',move_out:'کاتی چۆڵکردن',
 'Recorded receipts':'پارەی وەرگیراوی تۆمارکراو','Deposit liability':'قەرزی بارمتە','Owner rental receipts':'کرێی وەرگیراوی خاوەن موڵک','Brokerage commission':'کرێی ناوبژیوانی','Platform revenue':'داهاتی سیستەم','Service / maintenance receipts':'پارەی خزمەتگوزاری و چاککردنەوە','Deposit refund paid':'بارمتەی گەڕێنراوە','Authorized deposit deduction':'کەمکردنەوەی ڕێگەپێدراوی بارمتە','External owner settlement':'یەکلاییکردنەوەی حسابی خاوەن موڵک','External settlement clearing':'حسابی یەکلاییکردنەوە','Maintenance expense liability':'قەرزی خەرجی چاککردنەوە','Maintenance expense':'خەرجی چاککردنەوە','Maintenance payable':'قەرزی چاککردنەوە',
 create:'دروستکردن',verify:'پشتڕاستکردنەوە',submit:'ناردن',approve:'پەسەندکردن',reject:'ڕەتکردنەوە',login:'چوونەژوورەوە',register:'تۆمارکردن',update:'نوێکردنەوە',propose:'پێشنیارکردن',accept:'قبوڵکردن',end:'کۆتاییهێنان',signature:'واژۆ',formalities:'ڕێکاری یاسایی',activate:'چالاککردن',terminate:'کۆتاییهێنان',request_renewal:'داواکاری نوێکردنەوە',request_termination:'داواکاری کۆتاییهێنان',run:'جێبەجێکردن',record:'تۆمارکردن',settle:'یەکلاییکردنەوە',upload:'بارکردن',seed:'داتای نموونە',
 user:'بەکارهێنەر',property:'موڵک',unit:'یەکە',assignment:'ئەرک',contract:'گرێبەست',template:'نموونە',service:'خزمەتگوزاری',reading:'خوێندنەوەی پێوەر',billing:'پسوڵەسازی',payment:'پارەدان',deposit:'بارمتە',fee:'کرێ',document:'بەڵگە',settlement:'یەکلاییکردنەوە',database:'بنکەدراوە'
};
export const t=(v)=>labels[v]??v??'—';
export const money=(v,c='IQD')=>new Intl.NumberFormat('ckb-IQ',{maximumFractionDigits:2,minimumFractionDigits:c==='USD'?2:0}).format(Number(v||0)/100)+' '+t(c);
export const num=v=>new Intl.NumberFormat('ckb-IQ').format(Number(v||0));
export const val=v=>String(Number(v)/100);
export const today=()=>new Date().toISOString().slice(0,10);
export const types=['House','Apartment','Villa','Office','Shop','Commercial','Warehouse'];
export const services=['Electricity','Water','Security','Maintenance','Other'];
